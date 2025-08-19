import uuid
import logging
import os
from datetime import datetime
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.utils import timezone
from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_api
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from .model_definitions import Customer, User, Cust_category

logger = logging.getLogger(__name__)

def add_cors_headers(response):
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response

def generate_unique_cust_code(user):
    """Generate a unique customer code for the given user"""
    prefix = f"CUST-{user.id}"
    while True:
        unique_part = uuid.uuid4().hex[:8].upper()
        cust_code = f"{prefix}-{unique_part}"
        if not Customer.objects.filter(cust_code=cust_code).exists():
            return cust_code

@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_customers_from_sheet(request):
    """Updates customers from sheet payload, with proper handling of updates vs creates."""
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))
    
    try:
        data = request.data
        headers = data.get("headers", [])
        rows = data.get("rows", [])
        imported_count = 0
        DUPLICATE_THRESHOLD = 0.85

        for row in rows:
            customer_data = dict(zip(headers, row))

            # Validate required user_id
            user_id = customer_data.get("user_id")
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                logger.warning(f"User {user_id} not found.")
                continue

            # Validate and extract required fields
            new_name = (customer_data.get("cust_comname") or "").strip()
            required_fields = {
                "cust_comname": new_name,
                "first_name": customer_data.get("first_name"),
                "last_name": customer_data.get("last_name"),
                "cust_phn": customer_data.get("cust_phn"),
                "pin": customer_data.get("pin")
            }

            missing = next((field for field, val in required_fields.items() if val is None or (isinstance(val, str) and not val.strip())), None)
            if missing:
                logger.warning(f"Skipping row: Missing required field '{missing}' for customer: {new_name or 'N/A'}")
                continue

            try:
                cust_phn_val = int(required_fields["cust_phn"])
                pin_val = int(required_fields["pin"])
            except (ValueError, TypeError):
                logger.warning(f"Skipping row due to invalid phone/pin for customer: {new_name}")
                continue

            # Foreign key: category
            category = None
            cat_id = customer_data.get("category_id")
            if cat_id:
                try:
                    category = Cust_category.objects.get(id=cat_id)
                except Cust_category.DoesNotExist:
                    pass  # optional

            # Handle cust_code - generate unique code if empty
            cust_code = customer_data.get("cust_code") or ""
            cust_code = cust_code.strip()
            
            cust_id = customer_data.get("cust_id")

            # Try to find existing customer by cust_id first, then cust_code
            existing_customer = None
            if cust_id:
                try:
                    existing_customer = Customer.objects.get(cust_id=cust_id, user=user)
                except Customer.DoesNotExist:
                    pass
            
            if not existing_customer and cust_code:
                try:
                    existing_customer = Customer.objects.get(cust_code=cust_code, user=user)
                except Customer.DoesNotExist:
                    pass

            if existing_customer:
                # UPDATE existing customer (no duplicate check needed)
                existing_customer.category = category
                existing_customer.cust_comname = new_name
                existing_customer.first_name = required_fields["first_name"]
                existing_customer.last_name = required_fields["last_name"]
                existing_customer.cust_phn = cust_phn_val
                existing_customer.pin = pin_val
                existing_customer.cust_email = customer_data.get("cust_email", "")
                existing_customer.address = customer_data.get("address", "")
                existing_customer.city = customer_data.get("city", "")
                existing_customer.state = customer_data.get("state", "")
                existing_customer.country = customer_data.get("country", "")
                existing_customer.gstin = customer_data.get("gstin", "")
                existing_customer.lisc_no = customer_data.get("lisc_no", "")
                existing_customer.save()
                imported_count += 1
                logger.info(f"Updated customer: {new_name}")
            else:
                # CREATE new customer - check for duplicates ONLY for new records
                existing_customers = Customer.objects.filter(user=user)
                if new_name and existing_customers.exists():
                    names = [c.cust_comname for c in existing_customers]
                    vectorizer = TfidfVectorizer().fit_transform([new_name] + names)
                    scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                    if scores.max() >= DUPLICATE_THRESHOLD:
                        similar = names[int(scores.argmax())]
                        logger.info(f"Skipping duplicate '{new_name}', matches '{similar}' (score {scores.max():.2f})")
                        continue

                # Generate unique cust_code if empty
                if not cust_code:
                    cust_code = generate_unique_cust_code(user)

                # Create new customer
                try:
                    Customer.objects.create(
                        cust_code=cust_code,
                        user=user,
                        category=category,
                        cust_comname=new_name,
                        first_name=required_fields["first_name"],
                        last_name=required_fields["last_name"],
                        cust_phn=cust_phn_val,
                        pin=pin_val,
                        cust_email=customer_data.get("cust_email", ""),
                        address=customer_data.get("address", ""),
                        city=customer_data.get("city", ""),
                        state=customer_data.get("state", ""),
                        country=customer_data.get("country", ""),
                        gstin=customer_data.get("gstin", ""),
                        lisc_no=customer_data.get("lisc_no", "")
                    )
                    imported_count += 1
                    logger.info(f"Created new customer: {new_name} with code: {cust_code}")
                except Exception as create_error:
                    logger.error(f"Failed to create customer {new_name}: {create_error}")
                    # If cust_code still conflicts, generate another one
                    if "Duplicate entry" in str(create_error):
                        cust_code = generate_unique_cust_code(user)
                        try:
                            Customer.objects.create(
                                cust_code=cust_code,
                                user=user,
                                category=category,
                                cust_comname=new_name,
                                first_name=required_fields["first_name"],
                                last_name=required_fields["last_name"],
                                cust_phn=cust_phn_val,
                                pin=pin_val,
                                cust_email=customer_data.get("cust_email", ""),
                                address=customer_data.get("address", ""),
                                city=customer_data.get("city", ""),
                                state=customer_data.get("state", ""),
                                country=customer_data.get("country", ""),
                                gstin=customer_data.get("gstin", ""),
                                lisc_no=customer_data.get("lisc_no", "")
                            )
                            imported_count += 1
                            logger.info(f"Created new customer: {new_name} with retry code: {cust_code}")
                        except Exception as retry_error:
                            logger.error(f"Failed to create customer {new_name} on retry: {retry_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))
    
    except Exception as e:
        logger.error("update_customers_from_sheet failed: %s", e, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_customers_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))
    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))
        
        customers = Customer.objects.filter(user_id=user_id).select_related("category")
        headers = [
            "cust_id", "cust_code", "user_id", "category_id", "cust_comname",
            "first_name", "last_name", "cust_phn", "cust_email", "address",
            "city", "state", "country", "gstin", "lisc_no", "pin", "created"
        ]
        data = []
        for c in customers:
            data.append([
                str(c.cust_id),
                c.cust_code,
                c.user.id,
                c.category.id if c.category else "",
                c.cust_comname,
                c.first_name,
                c.last_name,
                c.cust_phn,
                c.cust_email or "",
                c.address or "",
                c.city or "",
                c.state or "",
                c.country or "",
                c.gstin or "",
                c.lisc_no or "",
                c.pin,
                c.created.strftime("%Y-%m-%d %H:%M:%S")
            ])
        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    except Exception as e:
        logger.error("get_customers_table failed: %s", e, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

@csrf_exempt
@api_view(["POST", "OPTIONS"])
def customers_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))
    try:
        MASTER_SHEET_ID = "19is0TIdF6omBZBNjn5x9DBlPZUpd1wlY07qpk0M5ZTg"
        SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
        credentials_path = os.path.join(settings.BASE_DIR, "credentials.json")
        creds = service_account.Credentials.from_service_account_file(credentials_path, scopes=SCOPES)
        sheets_service = build_google_api("sheets", "v4", credentials=creds)
        
        # Initialize sheet with headers if empty
        try:
            result = sheets_service.spreadsheets().values().get(
                spreadsheetId=MASTER_SHEET_ID,
                range="A1:Q1"
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty
                headers = [
                    ["cust_id", "cust_code", "user_id", "category_id", "cust_comname",
                     "first_name", "last_name", "cust_phn", "cust_email", "address",
                     "city", "state", "country", "gstin", "lisc_no", "pin", "created"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:Q1",
                    valueInputOption="RAW",
                    body={"values": headers}
                ).execute()
        except Exception as e:
            logger.warning(f"Could not initialize sheet headers: {e}")
        
        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as exc:
        logger.error("customers_create_sheet failed: %s", exc, exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))
