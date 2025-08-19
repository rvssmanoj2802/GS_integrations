"""Leads-specific API endpoints split out from the original monolithic api_views.py
This keeps the codebase more organised and discoverable.
"""
import os
import uuid
import logging
import traceback
from datetime import datetime

from django.conf import settings
from django.db import connection
from django.views.decorators.csrf import csrf_exempt
from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_api
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.contrib.auth.hashers import check_password
from decimal import Decimal, InvalidOperation
from django.utils import timezone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .model_definitions import Leads, User, Jackbot

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

def add_cors_headers(response):
    """Add permissive CORS headers to the given response object."""
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With"
    return response

def generate_unique_lead_code(user):
    """Generate a unique lead code for the given user"""
    prefix = f"LEAD-{user.id}"
    while True:
        unique_part = uuid.uuid4().hex[:8].upper()
        lead_code = f"{prefix}-{unique_part}"
        return lead_code

def column_to_letter(column: int) -> str:
    """Convert 0-indexed column number to A-Z letters (e.g. 0 → "A")."""
    result = ""
    while column >= 0:
        result = chr(column % 26 + 65) + result
        column = column // 26 - 1
    return result

def get_all_user_ids():
    """Return list of user IDs from DB (utility, currently unused)."""
    try:
        with connection.cursor() as cursor:
            user_table = User._meta.db_table
            cursor.execute(f"SELECT id FROM {user_table}")
            return [str(r[0]) for r in cursor.fetchall()]
    except Exception as exc:
        logger.error("Unable to fetch user IDs: %s", exc, exc_info=True)
        return []

# ---------------------------------------------------------------------------
# Leads Sheet management
# ---------------------------------------------------------------------------

@csrf_exempt
@api_view(["POST", "OPTIONS"])
def leads_create_sheet(request):
    """Return a cleaned master Leads Sheet URL (used by Apps Script)."""
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        MASTER_SHEET_ID = "1t4OQ4YuRe7seqy5OCFKJuByhCCOg5yoWeZUmXJo9dkA"
        credentials_path = os.path.join(settings.BASE_DIR, "credentials.json")
        creds = service_account.Credentials.from_service_account_file(
            credentials_path, 
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        sheets_service = build_google_api("sheets", "v4", credentials=creds)

        # Initialize sheet with headers if empty
        try:
            result = sheets_service.spreadsheets().values().get(
                spreadsheetId=MASTER_SHEET_ID,
                range="A1:N1"
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty - INCLUDE LEAD ID
                headers = [
                    ["lead_id", "user_id", "first_name", "last_name", "company_name",
                     "phn_num", "lead_email", "requirement", "city", "state",
                     "country", "source", "created", "bot_id"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:N1",
                    valueInputOption="RAW",
                    body={"values": headers}
                ).execute()
                
                # Format header row
                sheets_service.spreadsheets().batchUpdate(
                    spreadsheetId=MASTER_SHEET_ID,
                    body={
                        "requests": [{
                            "repeatCell": {
                                "range": {
                                    "startRowIndex": 0,
                                    "endRowIndex": 1,
                                    "startColumnIndex": 0,
                                    "endColumnIndex": 14
                                },
                                "cell": {
                                    "userEnteredFormat": {
                                        "textFormat": {"bold": True}
                                    }
                                },
                                "fields": "userEnteredFormat.textFormat.bold"
                            }
                        }]
                    }
                ).execute()
        except Exception as e:
            logger.warning(f"Could not initialize sheet headers: {e}")

        # Clear data rows (keep headers)
        try:
            sheets_service.spreadsheets().values().clear(
                spreadsheetId=MASTER_SHEET_ID, 
                range="A2:N"
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as exc:
        logger.error("leads_create_sheet failed: %s", exc, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# ---------------------------------------------------------------------------
# Leads CRUD sync endpoints
# ---------------------------------------------------------------------------

@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_leads_from_sheet(request):
    """Updates leads from sheet payload, with proper handling of updates vs creates."""
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        data = request.data
        headers = data.get("headers", [])
        rows = data.get("rows", [])
        user_id = data.get("user_id")
        imported_count = 0
        DUPLICATE_THRESHOLD = 0.85

        logger.info("Processing %d rows for user_id: %s", len(rows), user_id)

        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))
        
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return add_cors_headers(Response({"success": False, "error": f"Invalid user_id: {user_id}"}, status=400))

        for row in rows:
            try:
                lead_data = dict(zip(headers, row))

                # Validate and extract required fields
                first_name = (lead_data.get("first_name") or "").strip()
                last_name = (lead_data.get("last_name") or "").strip()
                company_name = (lead_data.get("company_name") or "").strip()
                lead_email = (lead_data.get("lead_email") or "").strip()

                # Check required fields
                if not first_name or not last_name or not company_name or not lead_email:
                    logger.warning(f"Skipping row: Missing required fields for lead: {first_name} {last_name}")
                    continue

                # Get unique identifiers for finding existing leads
                lead_id = lead_data.get("lead_id")

                # Validate numeric fields
                try:
                    phn_num = int(lead_data.get("phn_num") or 0)
                except (ValueError, TypeError):
                    logger.warning(f"Invalid phone number for lead: {first_name} {last_name}")
                    phn_num = 0

                # Look up foreign key: bot
                bot = None
                bot_id = lead_data.get("bot_id")
                if bot_id:
                    try:
                        bot = Jackbot.objects.get(id=bot_id)
                    except Jackbot.DoesNotExist:
                        logger.warning(f"Invalid bot_id: {bot_id} for lead: {first_name} {last_name}")

                # Validate source
                source = lead_data.get("source", "Website")
                valid_sources = [choice[0] for choice in Leads.sourcechoice]
                if source not in valid_sources:
                    logger.warning(f"Invalid source '{source}'; defaulting to 'Website'")
                    source = "Website"

                # Extract other fields
                requirement = lead_data.get("requirement", "").strip()
                city = lead_data.get("city", "").strip()
                state = lead_data.get("state", "").strip()
                country = lead_data.get("country", "").strip()

                # Try to find existing lead by ID first
                existing_lead = None
                if lead_id:
                    try:
                        existing_lead = Leads.objects.get(lead_id=lead_id, user=user)
                    except Leads.DoesNotExist:
                        pass
                
                # Fallback to email + phone lookup if no ID provided or ID not found
                if not existing_lead:
                    existing_lead = Leads.objects.filter(
                        user=user,
                        lead_email=lead_email,
                        phn_num=phn_num
                    ).first()

                if existing_lead:
                    # UPDATE existing lead (allows all field changes!)
                    changed = False
                    updates = [
                        ("first_name", first_name),
                        ("last_name", last_name),
                        ("company_name", company_name),
                        ("lead_email", lead_email),
                        ("phn_num", phn_num),
                        ("requirement", requirement),
                        ("city", city),
                        ("state", state),
                        ("country", country),
                        ("source", source),
                        ("bot", bot),
                    ]
                    
                    for field_name, new_value in updates:
                        if getattr(existing_lead, field_name) != new_value:
                            setattr(existing_lead, field_name, new_value)
                            changed = True
                    
                    if changed:
                        existing_lead.save()
                        imported_count += 1
                        logger.info(f"Updated lead: {first_name} {last_name} - {company_name}")
                else:
                    # CREATE new lead - check for duplicates ONLY for new records
                    existing_leads = Leads.objects.filter(user=user)
                    if company_name and existing_leads.exists():
                        companies = [l.company_name for l in existing_leads]
                        try:
                            vectorizer = TfidfVectorizer().fit_transform([company_name] + companies)
                            scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                            if scores.max() >= DUPLICATE_THRESHOLD:
                                similar = companies[int(scores.argmax())]
                                logger.info(f"Skipping duplicate lead '{company_name}', matches '{similar}' (score {scores.max():.2f})")
                                continue
                        except Exception as similarity_error:
                            logger.warning(f"Could not perform similarity check for {company_name}: {similarity_error}")

                    # Create new lead
                    try:
                        new_lead_id = lead_id if lead_id else uuid.uuid4()
                        Leads.objects.create(
                            lead_id=new_lead_id,
                            user=user,
                            first_name=first_name,
                            last_name=last_name,
                            company_name=company_name,
                            phn_num=phn_num,
                            lead_email=lead_email,
                            requirement=requirement,
                            city=city,
                            state=state,
                            country=country,
                            source=source,
                            bot=bot,
                            created=timezone.now()
                        )
                        imported_count += 1
                        logger.info(f"Created new lead: {first_name} {last_name} - {company_name}")
                    except Exception as create_error:
                        logger.error(f"Failed to create lead {first_name} {last_name}: {create_error}")

            except Exception as row_err:
                logger.error("Row processing error: %s", row_err, exc_info=True)

        return add_cors_headers(Response({"success": True, "imported": imported_count}))
    except Exception as exc:
        logger.error("update_leads_from_sheet failed: %s", exc, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# Keep the old endpoint name for backward compatibility
update_database_from_sheet = update_leads_from_sheet

# ---------------------------------------------------------------------------
# Leads table export
# ---------------------------------------------------------------------------

@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_leads_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        leads = Leads.objects.filter(user_id=user_id).select_related("user", "bot")
        headers = [
            "lead_id", "user_id", "first_name", "last_name", "company_name",
            "phn_num", "lead_email", "requirement", "city", "state",
            "country", "source", "created", "bot_id"
        ]
        data = []
        for lead in leads:
            data.append([
                str(lead.lead_id),
                str(lead.user.id) if lead.user else "",
                lead.first_name or "",
                lead.last_name or "",
                lead.company_name or "",
                lead.phn_num or "",
                lead.lead_email or "",
                lead.requirement or "",
                lead.city or "",
                lead.state or "",
                lead.country or "",
                lead.source or "",
                lead.created.strftime("%Y-%m-%d %H:%M:%S") if lead.created else "",
                str(lead.bot.id) if lead.bot else "",
            ])
        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    except Exception as exc:
        logger.error("get_leads_table failed: %s", exc, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# ---------------------------------------------------------------------------
# Authentication helper - FIXED for plain text passwords
# ---------------------------------------------------------------------------

@csrf_exempt
@api_view(["POST", "OPTIONS"])
def get_user_id(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        data = request.data
        email = data.get("email")
        password = data.get("password")

        if not email or not password:
            return add_cors_headers(Response({
                "success": False,
                "error": "Email and password required."
            }, status=400))

        try:
            user = User.objects.get(email=email)
            
            # Since passwords are stored as plain text, use direct comparison first
            if user.password == password:
                logger.info(f"User {email} authenticated with plain text password")
                return add_cors_headers(Response({
                    "success": True,
                    "user_id": user.id
                }))
            
            # Fallback: Try hashed password check (in case some passwords are hashed)
            try:
                if check_password(password, user.password):
                    logger.info(f"User {email} authenticated with hashed password")
                    return add_cors_headers(Response({
                        "success": True,
                        "user_id": user.id
                    }))
            except Exception as hash_error:
                logger.debug(f"Hashed password check failed for {email}: {hash_error}")
            
            # Authentication failed
            logger.warning(f"Authentication failed for {email}")
            return add_cors_headers(Response({
                "success": False,
                "error": "Invalid password."
            }, status=401))

        except User.DoesNotExist:
            logger.warning(f"User not found: {email}")
            return add_cors_headers(Response({
                "success": False,
                "error": "User not found."
            }, status=404))

    except Exception as exc:
        logger.error("get_user_id failed: %s", exc, exc_info=True)
        return add_cors_headers(Response({
            "success": False,
            "error": str(exc)
        }, status=500))

# ---------------------------------------------------------------------------
# Simple ping endpoint
# ---------------------------------------------------------------------------

@csrf_exempt
@api_view(["GET", "OPTIONS"])
def test_endpoint(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))
    return add_cors_headers(Response({"success": True, "message": "API is working!"}))
