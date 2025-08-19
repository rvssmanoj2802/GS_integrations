from django.shortcuts import render
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.http import JsonResponse
# Removed direct Google API imports, now using leads.utils
# from google.oauth2 import service_account
# from googleapiclient.discovery import build
import re
# import json # Not used after removing sync views
# from datetime import datetime # Not used after removing sync views

# Removed redundant SCOPES and SPREADSHEET_ID globals
# SCOPES = ['https://www.googleapis.com/auth/spreadsheets']
# SPREADSHEET_ID = None  # This will be set when a sheet is created

# Removed redundant get_google_sheets_service function
# def get_google_sheets_service():
#     """Get Google Sheets service using service account credentials."""
#     credentials = service_account.Credentials.from_service_account_file(
#         'credentials.json', scopes=SCOPES)
#     service = build('sheets', 'v4', credentials=credentials)
#     return service

# ---------------------------------------------------------------------------
# Generic per-entity Sheets manager
# ---------------------------------------------------------------------------

# mapping slug -> Django URL names used by the corresponding API views
ENTITY_CONFIG = {
    'leads': {
        'display': 'Leads',
        'create_sheet_url': 'api_create_sheet',
        'update_from_sheet_url': 'api_update_leads',
        'get_table_url': 'api_get_leads_table',
    },
    'products': {
        'display': 'Products',
        'create_sheet_url': 'products-create-sheet',
        'update_from_sheet_url': 'update-products-from-sheet',
        'get_table_url': 'get-products-table',
    },
    'customers': {
        'display': 'Customers',
        'create_sheet_url': 'create_customer_sheet',
        'update_from_sheet_url': 'update_customers_from_sheet',
        'get_table_url': 'get_customers_table',
    },
    'vendors': {
        'display': 'Vendors',
        'create_sheet_url': 'create_vendor_sheet',
        'update_from_sheet_url': 'update_vendors_from_sheet',
        'get_table_url': 'get_vendors_table',
    },
    'inventory_items': {
        'display': 'Inventory Items',
        'create_sheet_url': 'inv_items_create_sheet',
        'update_from_sheet_url': 'update_inv_items_from_sheet',
        'get_table_url': 'get_inv_items_table',
    },
    'production_employees': {
        'display': 'Production Employees',
        'create_sheet_url': 'production_employees_create_sheet',
        'update_from_sheet_url': 'update_production_employees_from_sheet',
        'get_table_url': 'get_production_employees_table',
    },
    'assets_machines': {
        'display': 'Assets & Machines',
        'create_sheet_url': 'create_machinery_sheet' if 'create_machinery_sheet' in globals() else 'api_assets_machines.machinery_create_sheet',
        'update_from_sheet_url': 'update_machinery_from_sheet',
        'get_table_url': 'get_machinery_table',
    },
}

def entity_sheets_view(request, entity):
    """Render the Google-Sheets manager for the requested entity slug."""
    if entity not in ENTITY_CONFIG:
        from django.http import Http404
        raise Http404("Unknown entity")

    cfg = ENTITY_CONFIG[entity]
    return render(
        request,
        'leads/entity_sheets.html',
        {
            'entity_slug': entity,
            'entity_name': cfg['display'],
            'entity_display_name': cfg['display'],  # For consistent naming in the template
            'create_sheet_url_name': cfg['create_sheet_url'],
            'update_from_sheet_url_name': cfg['update_from_sheet_url'],
            'get_table_url_name': cfg['get_table_url'],
        },
    )

# keep old URL (/sheets/) working for leads

def sheets_view(request):
    return entity_sheets_view(request, 'leads')

# New dashboard view
def dashboard_view(request):
    """Dashboard landing page to choose which table to manage."""
    tables = [
        {'name': cfg['display'], 'slug': slug}
        for slug, cfg in ENTITY_CONFIG.items()
    ]
    # sort nicely by display name
    tables.sort(key=lambda t: t['name'])
    return render(request, 'leads/dashboard.html', {'tables': tables})


@csrf_exempt
def open_sheet(request):
    """Open an existing Google Sheet."""
    if request.method == 'POST':
        sheet_url = request.POST.get('sheet_url')

        # Extract sheet ID from URL
        sheet_id_match = re.search(r'/d/([a-zA-Z0-9-_]+)', sheet_url)
        if sheet_id_match:
            sheet_id = sheet_id_match.group(1)
            # Note: This web_app_url logic might need adjustment depending on your final Apps Script deployment
            web_app_url = f"https://script.google.com/macros/s/YOUR_WEB_APP_ID/exec?sheetId={sheet_id}"

            return render(request, 'leads/sheets.html', {
                'sheet_id': sheet_id,
                'web_app_url': web_app_url
            })

    return render(request, 'leads/sheets.html')

