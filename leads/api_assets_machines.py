import uuid
import logging
import os
from datetime import datetime
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.utils import timezone
from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_api
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .model_definitions import Machinery, User, Product_Category as Prod_category

logger = logging.getLogger(__name__)

def add_cors_headers(response):
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response

# ----------------------------------------------------------------------------
# 1) CREATE / CLEAR MASTER SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def machinery_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        MASTER_SHEET_ID = "1yhhJDUFZNBuF2yBi7FptjL7ODeU1izUI8MkLZLSI0kM"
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
                range="A1:G1"  # ✅ Updated to G for 7 columns including ID
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty - INCLUDE MACHINERY ID
                headers = [
                    ["id", "user_id", "prod_cat_id", "asset_name", "daily_capacity", "unit", "created"]  # ✅ Added "id" as first column
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:G1",  # ✅ Updated to G1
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
                                    "endColumnIndex": 7  # ✅ Updated to 7 columns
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
                range="A2:G"  # ✅ Updated to G
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as exc:
        logger.error("machinery_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_machinery_from_sheet(request):
    """Updates machinery from sheet payload, with proper handling of updates vs creates."""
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
            rec = dict(zip(headers, row))

            # Validate and extract required fields
            asset_name = (rec.get("asset_name") or "").strip()
            if not asset_name:
                logger.warning("Missing asset_name; skipping.")
                continue

            # ✅ Get unique identifiers for finding existing machinery
            machinery_id = rec.get("id") or rec.get("machinery_id")

            # category FK (required)
            cat_id = rec.get("prod_cat_id") or rec.get("prod_cat")
            if not cat_id:
                logger.warning(f"Missing prod_cat_id for {asset_name}; skipping.")
                continue
            
            try:
                category = Prod_category.objects.get(id=cat_id)
            except Prod_category.DoesNotExist:
                logger.warning(f"Invalid prod_cat_id: {cat_id} for {asset_name}; skipping.")
                continue

            # Parse daily_capacity as Decimal
            try:
                daily_capacity_val = Decimal(str(rec.get("daily_capacity") or '0'))
            except (InvalidOperation, TypeError, ValueError):
                logger.warning(f"Invalid daily_capacity for {asset_name}; defaulting to 0.")
                daily_capacity_val = Decimal("0")

            unit = rec.get("unit") or ""

            # ✅ Try to find existing machinery by ID first, then by name and user
            existing_machinery = None
            if machinery_id:
                try:
                    existing_machinery = Machinery.objects.get(id=machinery_id, user=user)
                except Machinery.DoesNotExist:
                    pass
            
            # Fallback to name-based lookup only if no ID provided or ID not found
            if not existing_machinery:
                existing_machinery = Machinery.objects.filter(user=user, asset_name=asset_name).first()

            if existing_machinery:
                # UPDATE existing machinery (allows name changes!)
                changed = False
                updates = [
                    ("prod_cat", category),
                    ("asset_name", asset_name),  # ✅ Allow name updates!
                    ("daily_capacity", daily_capacity_val),
                    ("unit", unit),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_machinery, field_name) != new_value:
                        setattr(existing_machinery, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_machinery.save()
                    imported_count += 1
                    logger.info(f"Updated machinery: {asset_name}")
            else:
                # CREATE new machinery - check for duplicates ONLY for new records
                existing_machines = Machinery.objects.filter(user=user)
                if asset_name and existing_machines.exists():
                    names = [m.asset_name for m in existing_machines]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([asset_name] + names)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = names[int(scores.argmax())]
                            logger.info(f"Skipping duplicate machinery '{asset_name}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {asset_name}: {similarity_error}")

                # Create new machinery
                try:
                    Machinery.objects.create(
                        user=user,
                        prod_cat=category,
                        asset_name=asset_name,
                        daily_capacity=daily_capacity_val,
                        unit=unit,
                        created=timezone.now()
                    )
                    imported_count += 1
                    logger.info(f"Created new machinery: {asset_name}")
                except Exception as create_error:
                    logger.error(f"Failed to create machinery {asset_name}: {create_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))
    except Exception as e:
        logger.error("update_machinery_from_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_machinery_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        machinery = Machinery.objects.filter(user_id=user_id).select_related("prod_cat")
        headers = [
            "id", "user_id", "prod_cat_id", "asset_name", "daily_capacity", "unit", "created"  # ✅ Added "id" as first column
        ]
        data = []
        for m in machinery:
            data.append([
                m.id,  # ✅ Include machinery ID in data
                m.user.id,
                m.prod_cat.id,
                m.asset_name,
                float(m.daily_capacity),
                m.unit or "",
                m.created.strftime("%Y-%m-%d %H:%M:%S")
            ])
        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    except Exception as e:
        logger.error("get_machinery_table failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))
