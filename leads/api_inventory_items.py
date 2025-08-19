import os, logging, uuid
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework.decorators import api_view
from rest_framework.response import Response
from google.oauth2 import service_account
from googleapiclient.discovery import build as build_google_api
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .model_definitions import Inv_Item, Inventory_Category, Inv_Stores, Production_Plan, User

logger = logging.getLogger(__name__)

def add_cors_headers(r):
    r["Access-Control-Allow-Origin"] = "*"
    r["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    r["Access-Control-Allow-Headers"] = "Content-Type"
    return r

def generate_unique_item_code(user):
    """Generate a unique item code for the given user"""
    prefix = f"ITEM-{user.id}"
    while True:
        unique_part = uuid.uuid4().hex[:8].upper()
        item_code = f"{prefix}-{unique_part}"
        if not Inv_Item.objects.filter(item_code=item_code).exists():
            return item_code

# ----------------------------------------------------------------------------
# 1) CREATE / CLEAR MASTER SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def inv_items_create_sheet(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        SHEET_ID = "148s3p-XErfsKJw-MhnuJLErzutG6PE7tKPc7aJxDezU"
        credentials_path = os.path.join(settings.BASE_DIR, "credentials.json")
        creds = service_account.Credentials.from_service_account_file(
            credentials_path,
            scopes=["https://www.googleapis.com/auth/spreadsheets"]
        )
        sheets_service = build_google_api("sheets", "v4", credentials=creds)

        # Initialize sheet with headers if empty
        try:
            result = sheets_service.spreadsheets().values().get(
                spreadsheetId=SHEET_ID,
                range="A1:AC1"  # Updated range for all columns
            ).execute()
            
            values = result.get('values', [])
            if not values or not values[0]:
                # Add headers if sheet is empty
                headers = [
                    ["user_id", "inv_cat_id", "created", "item_code", "item_name",
                     "unit", "current_stock", "min_stock", "max_stock",
                     "buying_price", "packing_size", "pack_unit", "pack_type",
                     "label", "method", "pack_number", "store_id", "standard_lead_time",
                     "tat_choice", "inv_cost", "average_monthly_consumption",
                     "out_of_stock_rate", "cost_of_carry", "holding_period",
                     "wastage", "waste_cost", "updated", "item_type", "prod_plan_id"]
                ]
                sheets_service.spreadsheets().values().update(
                    spreadsheetId=SHEET_ID,
                    range="A1:AC1",
                    valueInputOption="RAW",
                    body={"values": headers}
                ).execute()
                
                # Format header row
                sheets_service.spreadsheets().batchUpdate(
                    spreadsheetId=SHEET_ID,
                    body={
                        "requests": [{
                            "repeatCell": {
                                "range": {
                                    "startRowIndex": 0,
                                    "endRowIndex": 1,
                                    "startColumnIndex": 0,
                                    "endColumnIndex": 29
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
                spreadsheetId=SHEET_ID,
                range="A2:AC"
            ).execute()
        except Exception as e:
            logger.warning(f"Could not clear sheet data: {e}")

        url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
        return add_cors_headers(Response({"success": True, "spreadsheet_url": url}))
    except Exception as e:
        logger.error("inv_items_create_sheet failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))

# ----------------------------------------------------------------------------
# 2) PUSH SHEET → DATABASE
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST", "OPTIONS"])
def update_inv_items_from_sheet(request):
    """Updates inventory items from sheet payload, with proper handling of updates vs creates."""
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
            item_code = (rec.get("item_code") or "").strip()
            item_name = (rec.get("item_name") or "").strip()
            
            if not item_name:
                logger.warning("Skipping row: Missing item_name")
                continue

            # --- lookup optional FKs ---
            inv_cat = None
            if rec.get("inv_cat_id"):
                try:
                    inv_cat = Inventory_Category.objects.get(id=rec["inv_cat_id"])
                except Inventory_Category.DoesNotExist:
                    logger.warning(f"Invalid inv_cat_id: {rec['inv_cat_id']} for item: {item_name}")

            store = None
            if rec.get("store_id"):
                try:
                    store = Inv_Stores.objects.get(id=rec["store_id"], user=user)
                except Inv_Stores.DoesNotExist:
                    logger.warning(f"Invalid store_id: {rec['store_id']} for item: {item_name}")

            prod_plan = None
            if rec.get("prod_plan_id"):
                try:
                    prod_plan = Production_Plan.objects.get(id=rec["prod_plan_id"], user=user)
                except Production_Plan.DoesNotExist:
                    logger.warning(f"Invalid prod_plan_id: {rec['prod_plan_id']} for item: {item_name}")

            # --- parse/clean scalars ---
            def to_decimal(key):
                try:
                    return Decimal(str(rec.get(key) or 0))
                except (InvalidOperation, TypeError):
                    return Decimal("0")

            current_stock = to_decimal("current_stock")
            min_stock = to_decimal("min_stock")
            max_stock = to_decimal("max_stock")
            buying_price = to_decimal("buying_price")
            packing_size = to_decimal("packing_size")
            wastage = to_decimal("wastage")

            unit = rec.get("unit") or None
            pack_unit = rec.get("pack_unit") or None
            pack_type = rec.get("pack_type") or None
            label = rec.get("label") or None
            method = rec.get("method") or "FIFO"
            tat_choice = rec.get("tat_choice") or "Days"
            item_type = rec.get("item_type") or "Others"
            try:
                standard_lead_time = int(rec.get("standard_lead_time") or 0)
            except (ValueError, TypeError):
                standard_lead_time = 0

            # Try to find existing item by item_code and user
            existing_item = None
            if item_code:
                existing_item = Inv_Item.objects.filter(user=user, item_code=item_code).first()

            if existing_item:
                # UPDATE existing item (allows name changes!)
                changed = False
                updates = [
                    ("inv_cat", inv_cat),
                    ("item_name", item_name),
                    ("unit", unit),
                    ("current_stock", current_stock),
                    ("min_stock", min_stock),
                    ("max_stock", max_stock),
                    ("buying_price", buying_price),
                    ("packing_size", packing_size),
                    ("pack_unit", pack_unit),
                    ("pack_type", pack_type),
                    ("label", label),
                    ("method", method),
                    ("store", store),
                    ("standard_lead_time", standard_lead_time),
                    ("tat_choice", tat_choice),
                    ("item_type", item_type),
                    ("prod_plan", prod_plan),
                    ("wastage", wastage),
                ]
                
                for field_name, new_value in updates:
                    if getattr(existing_item, field_name) != new_value:
                        setattr(existing_item, field_name, new_value)
                        changed = True
                
                if changed:
                    existing_item.save()
                    imported_count += 1
                    logger.info(f"Updated inventory item: {item_name}")
            else:
                # CREATE new item - check for duplicates ONLY for new records
                existing_items = Inv_Item.objects.filter(user=user)
                if item_name and existing_items.exists():
                    names = [i.item_name for i in existing_items]
                    try:
                        vectorizer = TfidfVectorizer().fit_transform([item_name] + names)
                        scores = cosine_similarity(vectorizer[0:1], vectorizer[1:]).flatten()
                        if scores.max() >= DUPLICATE_THRESHOLD:
                            similar = names[int(scores.argmax())]
                            logger.info(f"Skipping duplicate item '{item_name}', matches '{similar}' (score {scores.max():.2f})")
                            continue
                    except Exception as similarity_error:
                        logger.warning(f"Could not perform similarity check for {item_name}: {similarity_error}")

                # Generate unique item_code if empty
                if not item_code:
                    item_code = generate_unique_item_code(user)

                # Create new item
                try:
                    Inv_Item.objects.create(
                        user=user,
                        item_code=item_code,
                        inv_cat=inv_cat,
                        item_name=item_name,
                        unit=unit,
                        current_stock=current_stock,
                        min_stock=min_stock,
                        max_stock=max_stock,
                        buying_price=buying_price,
                        packing_size=packing_size,
                        pack_unit=pack_unit,
                        pack_type=pack_type,
                        label=label,
                        method=method,
                        store=store,
                        standard_lead_time=standard_lead_time,
                        tat_choice=tat_choice,
                        item_type=item_type,
                        prod_plan=prod_plan,
                        wastage=wastage,
                        created=timezone.now()
                    )
                    imported_count += 1
                    logger.info(f"Created new inventory item: {item_name} with code: {item_code}")
                except Exception as create_error:
                    logger.error(f"Failed to create inventory item {item_name}: {create_error}")

        return add_cors_headers(Response({"success": True, "imported": imported_count}))

    except Exception as e:
        logger.error("update_inv_items_from_sheet failed", exc_info=True)
        return add_cors_headers(Response({
            "success": False,
            "error": str(e)
        }, status=500))

# ----------------------------------------------------------------------------
# 3) PULL DATABASE → SHEET
# ----------------------------------------------------------------------------
@csrf_exempt
@api_view(["GET", "OPTIONS"])
def get_inv_items_table(request):
    if request.method == "OPTIONS":
        return add_cors_headers(Response({"success": True}))

    try:
        user_id = request.GET.get("user_id")
        if not user_id:
            return add_cors_headers(Response({"success": False, "error": "user_id is required"}, status=400))

        items = Inv_Item.objects.filter(user_id=user_id).select_related("inv_cat", "store", "prod_plan")
        headers = [
            "user_id", "inv_cat_id", "created", "item_code", "item_name",
            "unit", "current_stock", "min_stock", "max_stock",
            "buying_price", "packing_size", "pack_unit", "pack_type",
            "label", "method", "pack_number", "store_id", "standard_lead_time",
            "tat_choice", "inv_cost", "average_monthly_consumption",
            "out_of_stock_rate", "cost_of_carry", "holding_period",
            "wastage", "waste_cost", "updated", "item_type", "prod_plan_id"
        ]
        data = []
        for i in items:
            data.append([
                i.user.id,
                i.inv_cat.id if i.inv_cat else "",
                i.created.strftime("%Y-%m-%d %H:%M:%S"),
                i.item_code,
                i.item_name,
                i.unit or "",
                float(i.current_stock),
                float(i.min_stock),
                float(i.max_stock),
                float(i.buying_price),
                float(i.packing_size),
                i.pack_unit or "",
                i.pack_type or "",
                i.label or "",
                i.method,
                float(i.pack_number),
                i.store.id if i.store else "",
                i.standard_lead_time,
                i.tat_choice,
                float(i.inv_cost),
                float(i.average_monthly_consumption),
                float(i.out_of_stock_rate),
                float(i.cost_of_carry),
                i.holding_period,
                float(i.wastage or 0),
                float(i.waste_cost or 0),
                i.updated.strftime("%Y-%m-%d %H:%M:%S") if i.updated else "",
                i.item_type,
                i.prod_plan.id if i.prod_plan else "",
            ])

        return add_cors_headers(Response({"success": True, "headers": headers, "data": data}))
    except Exception as e:
        logger.error("get_inv_items_table failed", exc_info=True)
        return add_cors_headers(Response({"success": False, "error": str(e)}, status=500))
