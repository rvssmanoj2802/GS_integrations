import uuid
import logging
import os
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response

from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_api
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .model_definitions import Vendors, User, Inventory_Category as Inv_category

logger = logging.getLogger(__name__)

def add_cors_headers(response):
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response

def generate_unique_vend_code(user):
    """Generate a unique vendor code for the given user"""
    prefix = f"VEND-{user.id}"
    while True:
        unique_part = uuid.uuid4().hex[:8].upper()
        vend_code = f"{prefix}-{unique_part}"
        if not Vendors.objects.filter(vend_code=vend_code).exists():
            return vend_code

# ----------------------------------------------------------------------------
# 1) CREATE / CLEAR MASTER SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def vendors_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        MASTER_SHEET_ID = "1W7xDx6mNXTR0qfz8TWHHLk-TbcBmL2sIkBy6z5T2RCsg"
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
                range="A1:R1"
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty
                headers = [
                    ["vend_id", "vend_code", "user_id", "inv_cat_id", "vend_comname",
                     "first_name", "last_name", "vend_phn", "vend_email", "address",
                     "city", "state", "country", "gstin", "lisc_no", "pin", 
                     "rating_score", "created"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:R1",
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
                                    "endColumnIndex": 18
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
                range="A2:R"
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as e:
        logger.error("vendors_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_vendors_from_sheet(request):
    """Updates vendors from sheet payload, with proper handling of updates vs creates."""
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        data = request.data
        headers = data.get("headers", [])
        rows = data.get("rows", [])
        user_id = data.get("user_id")
        imported_count = 0
        DUPLICATE_THRESHOLD = 0.85

        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))
        
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return add_cors_headers(Response({"success": False, "error": f"Invalid user_id: {user_id}"}, status=400))

        for row in rows:
            vendor_data = dict(zip(headers, row))

            # Validate and extract required fields
            vend_comname = (vendor_data.get("vend_comname") or "").strip()
            first_name = (vendor_data.get("first_name") or "").strip()
            last_name = (vendor_data.get("last_name") or "").strip()

            if not vend_comname or not first_name or not last_name:
                logger.warning(f"Skipping row: Missing required fields for vendor: {vend_comname}")
                continue

            # Get unique identifiers for finding existing vendors
            vend_id = vendor_data.get("vend_id")
            vend_code = (vendor_data.get("vend_code") or "").strip()

            # Validate numeric fields
            try:
                vend_phn = int(vendor_data.get("vend_phn") or 0)
                pin = int(vendor_data.get("pin") or 0)
            except (ValueError, TypeError):
                logger.warning(f"Invalid phone/pin for vendor: {vend_comname}")
                continue

            # Look up foreign key: inventory category
            inv_cat = None
            cat_id = vendor_data.get("inv_cat_id")
            if cat_id:
                try:
                    inv_cat = Inv_category.objects.get(id=cat_id)
                except Inv_category.DoesNotExist:
                    logger.warning(f"Invalid inv_cat_id: {cat_id} for vendor: {vend_comname}")

            # Extract other fields
            vend_email = vendor_data.get("vend_email", "").strip()
            address = vendor_data.get("address", "").strip()
            city = vendor_data.get("city", "").strip()
            state = vendor_data.get("state", "").strip()
            country = vendor_data.get("country", "").strip()
            gstin = vendor_data.get("gstin", "").strip()
            lisc_no = vendor_data.get("lisc_no", "").strip()
            rating_score = vendor_data.get("rating_score")

            # Try to find existing vendor by ID first, then by code
            existing_vendor = None
            if vend_id:
                try:
                    existing_vendor = Vendors.objects.get(vend_id=vend_id, user=user)
                except Vendors.DoesNotExist:
                    pass
            
            if not existing_vendor and vend_code:
                try:
                    existing_vendor = Vendors.objects.get(vend_code=vend_code, user=user)
                except Vendors.DoesNotExist:
                    pass

            if existing_vendor:
                # UPDATE existing vendor
                changed = False
                updates = [
                    ("vend_code", vend_code),
                    ("inv_cat", inv_cat),
                    ("vend_comname", vend_comname),
                    ("first_name", first_name),
                    ("last_name", last_name),
                    ("vend_phn", vend_phn),
                    ("vend_email", vend_email),
                    ("address", address),
                    ("city", city),
                    ("state", state),
                    ("country", country),
                    ("gstin", gstin),
                    ("lisc_no", lisc_no),
                    ("pin", pin),
                    ("rating_score", rating_score),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_vendor, field_name) != new_value:
                        setattr(existing_vendor, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_vendor.save()
                    imported_count += 1
                    logger.info(f"Updated vendor: {vend_comname}")
            else:
                # CREATE new vendor - check for duplicates ONLY for new records
                existing_vendors = Vendors.objects.filter(user=user)
                if vend_comname and existing_vendors.exists():
                    names = [v.vend_comname for v in existing_vendors]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([vend_comname] + names)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = names[int(scores.argmax())]
                            logger.info(f"Skipping duplicate vendor '{vend_comname}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {vend_comname}: {similarity_error}")

                # Generate unique vend_code if empty
                if not vend_code:
                    vend_code = generate_unique_vend_code(user)

                # Create new vendor
                try:
                    Vendors.objects.create(
                        vend_id=uuid.uuid4(),
                        vend_code=vend_code,
                        user=user,
                        inv_cat=inv_cat,
                        vend_comname=vend_comname,
                        first_name=first_name,
                        last_name=last_name,
                        vend_phn=vend_phn,
                        vend_email=vend_email,
                        address=address,
                        city=city,
                        state=state,
                        country=country,
                        gstin=gstin,
                        lisc_no=lisc_no,
                        pin=pin,
                        rating_score=rating_score,
                        created=timezone.now()
                    )
                    imported_count += 1
                    logger.info(f"Created new vendor: {vend_comname} with code: {vend_code}")
                except Exception as create_error:
                    logger.error(f"Failed to create vendor {vend_comname}: {create_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))

    except Exception as e:
        logger.error("update_vendors_from_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_vendors_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        vendors = Vendors.objects.filter(user_id=user_id).select_related("inv_cat")
        headers = [
            "vend_id", "vend_code", "user_id", "inv_cat_id", "vend_comname",
            "first_name", "last_name", "vend_phn", "vend_email", "address",
            "city", "state", "country", "gstin", "lisc_no", "pin", 
            "rating_score", "created"
        ]
        data = []
        for v in vendors:
            data.append([
                str(v.vend_id),
                v.vend_code,
                v.user.id,
                v.inv_cat.id if v.inv_cat else "",
                v.vend_comname,
                v.first_name,
                v.last_name,
                v.vend_phn,
                v.vend_email or "",
                v.address or "",
                v.city or "",
                v.state or "",
                v.country or "",
                v.gstin or "",
                v.lisc_no or "",
                v.pin,
                v.rating_score or "",
                v.created.strftime("%Y-%m-%d %H:%M:%S"),
            ])

        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    
    except Exception as e:
        logger.error("get_vendors_table failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))
