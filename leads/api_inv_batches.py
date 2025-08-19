import logging
import uuid
from decimal import Decimal, InvalidOperation
import os
from datetime import datetime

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
    Inv_item_batches,
    Inv_Item,
    User,
    Production_Plan,
)

logger = logging.getLogger(__name__)

def add_cors_headers(response):
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    return response

def generate_unique_batch_code(inv_item):
    """Generate a unique batch code for the given inventory item"""
    prefix = f"BATCH-{inv_item.item_code}"
    while True:
        unique_part = uuid.uuid4().hex[:6].upper()
        batch_code = f"{prefix}-{unique_part}"
        if not Inv_item_batches.objects.filter(batch_number=batch_code).exists():
            return batch_code

# ----------------------------------------------------------------------------
# 1) CREATE / CLEAR MASTER SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def inv_batches_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        MASTER_SHEET_ID = "1jlPIo6fiSS-kKtBUZeGmHxEeDT_0_5G8XCuAVU3SlcM"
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
                range="A1:I1"  # 9 columns including ID
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty - INCLUDE ID
                headers = [
                    ["id", "user_id", "inv_item_id", "batch_number", "quantity",
                     "new_price", "entry_date", "expiry_date", "prod_plan_id"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=MASTER_SHEET_ID,
                    range="A1:I1",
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
                                    "endColumnIndex": 9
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
                range="A2:I"
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{MASTER_SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as exc:
        logger.error("inv_batches_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(exc)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_inv_batches_from_sheet(request):
    """Updates inventory batches from sheet payload, with proper handling of updates vs creates."""
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        data = request.data
        headers = data.get('headers', [])
        rows = data.get('rows', [])
        user_id = data.get('user_id')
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
            inv_item_id = rec.get('inv_item_id')
            batch_number = (rec.get('batch_number') or "").strip()
            
            if not inv_item_id:
                logger.warning('Skipping batch row: no inv_item_id')
                continue

            # Get inventory item
            try:
                inv_item = Inv_Item.objects.get(id=inv_item_id, user=user)
            except Inv_Item.DoesNotExist:
                logger.warning(f'Invalid inv_item_id: {inv_item_id} for user: {user_id}')
                continue

            # Get unique identifiers for finding existing batches
            batch_id = rec.get('id')

            # Parse numeric fields
            def to_decimal(key):
                try:
                    return Decimal(str(rec.get(key) or 0))
                except (InvalidOperation, TypeError):
                    return Decimal('0')

            quantity = to_decimal('quantity')
            new_price = to_decimal('new_price')

            # Parse date fields
            entry_date = rec.get('entry_date')
            if entry_date:
                try:
                    entry_date = datetime.strptime(entry_date, '%Y-%m-%d').date()
                except (ValueError, TypeError):
                    entry_date = timezone.now().date()
            else:
                entry_date = timezone.now().date()

            expiry_date = rec.get('expiry_date')
            if expiry_date:
                try:
                    expiry_date = datetime.strptime(expiry_date, '%Y-%m-%d').date()
                except (ValueError, TypeError):
                    expiry_date = None
            else:
                expiry_date = None

            # Look up optional foreign key: production plan
            prod_plan = None
            if rec.get('prod_plan_id'):
                try:
                    prod_plan = Production_Plan.objects.get(id=rec['prod_plan_id'], user=user)
                except Production_Plan.DoesNotExist:
                    logger.warning(f"Invalid prod_plan_id: {rec['prod_plan_id']} for batch: {batch_number}")

            # ✅ Try to find existing batch by ID first, then by batch_number and inv_item
            existing_batch = None
            if batch_id:
                try:
                    existing_batch = Inv_item_batches.objects.get(id=batch_id, inv_item__user=user)
                except Inv_item_batches.DoesNotExist:
                    pass
            
            # Fallback to batch_number lookup only if no ID provided or ID not found
            if not existing_batch and batch_number:
                existing_batch = Inv_item_batches.objects.filter(
                    inv_item=inv_item, 
                    batch_number=batch_number
                ).first()

            if existing_batch:
                # UPDATE existing batch (allows batch_number changes!)
                changed = False
                updates = [
                    ('batch_number', batch_number),  # ✅ Allow batch number updates!
                    ('quantity', quantity),
                    ('new_price', new_price),
                    ('entry_date', entry_date),
                    ('expiry_date', expiry_date),
                    ('prod_plan', prod_plan),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_batch, field_name) != new_value:
                        setattr(existing_batch, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_batch.save()
                    imported_count += 1
                    logger.info(f"Updated batch: {batch_number}")
            else:
                # CREATE new batch - check for duplicates ONLY for new records
                existing_batches = Inv_item_batches.objects.filter(inv_item=inv_item)
                if batch_number and existing_batches.exists():
                    batch_numbers = [b.batch_number for b in existing_batches]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([batch_number] + batch_numbers)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = batch_numbers[int(scores.argmax())]
                            logger.info(f"Skipping duplicate batch '{batch_number}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {batch_number}: {similarity_error}")

                # Generate unique batch_number if empty
                if not batch_number:
                    batch_number = generate_unique_batch_code(inv_item)

                # Create new batch
                try:
                    Inv_item_batches.objects.create(
                        inv_item=inv_item,
                        batch_number=batch_number,
                        quantity=quantity,
                        new_price=new_price,
                        entry_date=entry_date,
                        expiry_date=expiry_date,
                        prod_plan=prod_plan
                    )
                    imported_count += 1
                    logger.info(f"Created new batch: {batch_number} for item: {inv_item.item_name}")
                except Exception as create_error:
                    logger.error(f"Failed to create batch {batch_number}: {create_error}")

        return add_cors_headers(Response({'success': True, 'imported': imported_count}))

    except Exception as e:
        logger.error('update_inv_batches_from_sheet failed', exc_info=True)
        return add_cors_headers(Response({'success': False, 'error': str(e)}, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_inv_batches_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get('user_id')
        if not user_id:
            return add_cors_headers(Response({'success': False, 'error': 'user_id is required'}, status=400))

        batches = Inv_item_batches.objects.filter(inv_item__user_id=user_id).select_related('inv_item', 'prod_plan')
        headers = [
            'id', 'user_id', 'inv_item_id', 'batch_number', 'quantity',  # ✅ Added 'id' as first column
            'new_price', 'entry_date', 'expiry_date', 'prod_plan_id'
        ]
        data = []
        for b in batches:
            data.append([
                b.id,  # ✅ Include batch ID
                b.inv_item.user.id,
                b.inv_item.id,
                b.batch_number,
                float(b.quantity),
                float(b.new_price or 0),
                b.entry_date.strftime('%Y-%m-%d'),
                b.expiry_date.strftime('%Y-%m-%d') if b.expiry_date else '',
                b.prod_plan.id if b.prod_plan else ''
            ])

        return add_cors_headers(Response({'success': True, 'headers': headers, 'data': data}))
    except Exception as e:
        logger.error('get_inv_batches_table failed', exc_info=True)
        return add_cors_headers(Response({'success': False, 'error': str(e)}, status=500))
