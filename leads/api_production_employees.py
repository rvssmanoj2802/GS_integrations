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
from decimal import Decimal, InvalidOperation
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .model_definitions import Production_Employees, User

logger = logging.getLogger(__name__)

def add_cors_headers(response):
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response

def generate_unique_emp_code(user):
    """Generate a unique employee code for the given user"""
    prefix = f"EMP-{user.id}"
    while True:
        unique_part = uuid.uuid4().hex[:8].upper()
        emp_code = f"{prefix}-{unique_part}"
        if not Production_Employees.objects.filter(emp_code=emp_code).exists():
            return emp_code

# ----------------------------------------------------------------------------
# 1) CREATE / CLEAR MASTER SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def production_employees_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        MASTER_SHEET_ID = "1mNT45pJxoRKKdRYdTCjO_dAmBYHRFvCKkRSW8JUWKTY"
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
                range="A1:G1"
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty
                headers = [
                    ["user_id", "emp_code", "emp_name", "daily_working_hours", 
                     "salary", "hourly_rate", "created"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:G1",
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
                                    "endColumnIndex": 7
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
                range="A2:G"
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as exc:
        logger.error("production_employees_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_production_employees_from_sheet(request):
    """Updates employees from sheet payload, with proper handling of updates vs creates."""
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
            emp_data = dict(zip(headers, row))

            # Validate and extract required fields
            emp_code = (emp_data.get("emp_code") or "").strip()
            emp_name = (emp_data.get("emp_name") or "").strip()

            if not emp_name:
                logger.warning(f"Skipping row: Missing employee name")
                continue

            # Parse numeric fields with proper error handling
            try:
                daily_working_hours_val = Decimal(str(emp_data.get("daily_working_hours") or '0'))
            except (InvalidOperation, TypeError, ValueError):
                logger.warning(f"Invalid daily_working_hours for {emp_name}; defaulting to 0.")
                daily_working_hours_val = Decimal('0')

            try:
                salary_val = Decimal(str(emp_data.get("salary") or '0'))
            except (InvalidOperation, TypeError, ValueError):
                logger.warning(f"Invalid salary for {emp_name}; defaulting to 0.")
                salary_val = Decimal('0')

            try:
                hourly_rate_val = Decimal(str(emp_data.get("hourly_rate") or '0'))
            except (InvalidOperation, TypeError, ValueError):
                logger.warning(f"Invalid hourly_rate for {emp_name}; defaulting to 0.")
                hourly_rate_val = Decimal('0')

            # Try to find existing employee by emp_code first
            existing_employee = None
            if emp_code:
                existing_employee = Production_Employees.objects.filter(emp_code=emp_code, user=user).first()

            if existing_employee:
                # UPDATE existing employee
                changed = False
                updates = [
                    ("emp_name", emp_name),
                    ("daily_working_hours", daily_working_hours_val),
                    ("salary", salary_val),
                    ("hourly_rate", hourly_rate_val),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_employee, field_name) != new_value:
                        setattr(existing_employee, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_employee.save()
                    imported_count += 1
                    logger.info(f"Updated employee: {emp_name}")
            else:
                # CREATE new employee - check for duplicates ONLY for new records
                existing_employees = Production_Employees.objects.filter(user=user)
                if emp_name and existing_employees.exists():
                    names = [e.emp_name for e in existing_employees]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([emp_name] + names)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = names[int(scores.argmax())]
                            logger.info(f"Skipping duplicate employee '{emp_name}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {emp_name}: {similarity_error}")

                # Generate unique emp_code if empty
                if not emp_code:
                    emp_code = generate_unique_emp_code(user)

                # Create new employee
                try:
                    Production_Employees.objects.create(
                        user=user,
                        emp_code=emp_code,
                        emp_name=emp_name,
                        daily_working_hours=daily_working_hours_val,
                        salary=salary_val,
                        hourly_rate=hourly_rate_val,
                        created=timezone.now()
                    )
                    imported_count += 1
                    logger.info(f"Created new employee: {emp_name} with code: {emp_code}")
                except Exception as create_error:
                    logger.error(f"Failed to create employee {emp_name}: {create_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))
    except Exception as e:
        logger.error("update_production_employees_from_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_production_employees_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        employees = Production_Employees.objects.filter(user_id=user_id)
        headers = [
            "user_id", "emp_code", "emp_name", "daily_working_hours",
            "salary", "hourly_rate", "created"
        ]
        data = []
        for emp in employees:
            data.append([
                emp.user.id,
                emp.emp_code,
                emp.emp_name,
                float(emp.daily_working_hours),
                float(emp.salary),
                float(emp.hourly_rate),
                emp.created.strftime("%Y-%m-%d %H:%M:%S"),
            ])
        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    except Exception as e:
        logger.error("get_production_employees_table failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))
