import os
import logging
import uuid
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

from .model_definitions import (
    Products,
    User,
    Product_Category,
    Vendors,
    Manufacturer,
)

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
def products_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        SHEET_ID = "1fPX7_pr0_Sr6_SZky3U46BmlAEUuTqubjnBT-nFM8xw"
        creds_path = os.path.join(settings.BASE_DIR, "credentials.json")
        creds = service_account.Credentials.from_service_account_file(
            creds_path,
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        svc = build_google_api("sheets", "v4", credentials=creds)

        # Initialize sheet with headers if empty
        try:
            result = svc.spreadsheets().values().get(
                spreadsheetId=SHEET_ID,
                range="A1:N1"  # Updated to N to include product ID
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty - INCLUDE PRODUCT ID
                headers = [
                    ["id", "user_id", "category_id", "vendor_id", "manufacturer_id",
                     "prod_name", "created", "modified", "price", "tax_rate",
                     "unit", "description", "prod_image", "prod_moq"]
                ]
                svc.spreadsheets().values().update(
                    spreadsheetId=SHEET_ID,
                    range="A1:N1",
                    valueInputOption="RAW",
                    body={"values": headers}
                ).execute()
                
                # Format header row
                svc.spreadsheets().batchUpdate(
                    spreadsheetId=SHEET_ID,
                    body={
                        "requests": [{
                            "repeatCell": {
                                "range": {
                                    "startRowIndex": 0,
                                    "endRowIndex": 1,
                                    "startColumnIndex": 0,
                                    "endColumnIndex": 14  # Updated to 14 columns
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
            svc.spreadsheets().values().clear(
                spreadsheetId=SHEET_ID,
                range="A2:N"  # Updated to N
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as e:
        logger.error("products_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_products_from_sheet(request):
    """Updates products from sheet payload, with proper handling of updates vs creates."""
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
            product_data = dict(zip(headers, row))

            # Validate and extract required fields
            prod_name = (product_data.get("prod_name") or "").strip()
            if not prod_name:
                logger.warning("Skipping row: Missing product name")
                continue

            # Get unique identifiers for finding existing products
            product_id = product_data.get("id") or product_data.get("product_id")

            # Validate required numeric fields
            try:
                price = Decimal(str(product_data.get("price") or 0))
                tax_rate = float(product_data.get("tax_rate") or 0)
                prod_moq = Decimal(str(product_data.get("prod_moq") or 0))
            except (ValueError, TypeError, decimal.InvalidOperation) as e:
                logger.warning(f"Skipping row due to invalid numeric values for product: {prod_name} - {e}")
                continue

            # Look up foreign key relationships with proper error handling
            category = None
            if product_data.get("category_id"):
                try:
                    category = Product_Category.objects.get(id=product_data["category_id"])
                except Product_Category.DoesNotExist:
                    logger.warning(f"Invalid category_id: {product_data['category_id']} for product: {prod_name}")

            vendor = None
            if product_data.get("vendor_id"):
                try:
                    vendor = Vendors.objects.get(vend_id=product_data["vendor_id"], user=user)
                except Vendors.DoesNotExist:
                    if Vendors.objects.filter(vend_id=product_data["vendor_id"]).exists():
                        logger.warning(f"vendor_id {product_data['vendor_id']} does not belong to user {user_id}")
                    else:
                        logger.warning(f"vendor_id {product_data['vendor_id']} not found")

            manufacturer = None
            if product_data.get("manufacturer_id"):
                try:
                    manufacturer = Manufacturer.objects.get(id=product_data["manufacturer_id"])
                except Manufacturer.DoesNotExist:
                    logger.warning(f"Invalid manufacturer_id: {product_data['manufacturer_id']} for product: {prod_name}")

            unit = product_data.get("unit") or None
            description = product_data.get("description") or ""

            # Try to find existing product by ID first, then by name and user
            existing_product = None
            if product_id:
                try:
                    existing_product = Products.objects.get(id=product_id, user=user)
                except Products.DoesNotExist:
                    pass
            
            # Fallback to name-based lookup only if no ID provided or ID not found
            if not existing_product:
                existing_product = Products.objects.filter(prod_name=prod_name, user=user).first()

            if existing_product:
                # UPDATE existing product (allows name changes!)
                changed = False
                updates = [
                    ("category", category),
                    ("vendor", vendor),
                    ("manufacturer", manufacturer),
                    ("prod_name", prod_name),  # Allow name updates!
                    ("price", price),
                    ("tax_rate", tax_rate),
                    ("unit", unit),
                    ("description", description),
                    ("prod_moq", prod_moq),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_product, field_name) != new_value:
                        setattr(existing_product, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_product.modified = timezone.now()
                    existing_product.save()
                    imported_count += 1
                    logger.info(f"Updated product: {prod_name}")
            else:
                # CREATE new product - check for duplicates ONLY for new records
                existing_products = Products.objects.filter(user=user)
                if prod_name and existing_products.exists():
                    names = [p.prod_name for p in existing_products]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([prod_name] + names)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = names[int(scores.argmax())]
                            logger.info(f"Skipping duplicate product '{prod_name}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {prod_name}: {similarity_error}")

                # Create new product
                try:
                    Products.objects.create(
                        user=user,
                        category=category,
                        vendor=vendor,
                        manufacturer=manufacturer,
                        prod_name=prod_name,
                        price=price,
                        tax_rate=tax_rate,
                        unit=unit,
                        description=description,
                        prod_moq=prod_moq,
                        created=timezone.now(),
                        modified=timezone.now()
                    )
                    imported_count += 1
                    logger.info(f"Created new product: {prod_name}")
                except Exception as create_error:
                    logger.error(f"Failed to create product {prod_name}: {create_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))

    except Exception as e:
        logger.error("update_products_from_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_products_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        products = Products.objects.filter(user_id=user_id).select_related("category", "vendor", "manufacturer")
        headers = [
            "id", "user_id", "category_id", "vendor_id", "manufacturer_id",  # Include product ID
            "prod_name", "created", "modified", "price", "tax_rate",
            "unit", "description", "prod_image", "prod_moq"
        ]
        data = []
        for p in products:
            data.append([
                p.id,  # Include product ID in data
                p.user.id,
                p.category.id if p.category else "",
                str(p.vendor.vend_id) if p.vendor else "",
                p.manufacturer.id if p.manufacturer else "",
                p.prod_name,
                p.created.strftime("%Y-%m-%d %H:%M:%S"),
                p.modified.strftime("%Y-%m-%d %H:%M:%S"),
                float(p.price),
                p.tax_rate,
                p.unit or "",
                p.description or "",
                p.prod_image.url if p.prod_image else "",
                float(p.prod_moq),
            ])

        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    
    except Exception as e:
        logger.error("get_products_table failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))
