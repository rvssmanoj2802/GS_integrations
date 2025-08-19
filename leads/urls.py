from django.urls import path
from . import views, api_leads, api_products, api_customers, api_vendors, api_production_employees, api_assets_machines, api_inventory_items, api_inv_batches
from .api_products import products_create_sheet, update_products_from_sheet, get_products_table
from .api_customers import customers_create_sheet, update_customers_from_sheet, get_customers_table
from .api_vendors import vendors_create_sheet, update_vendors_from_sheet, get_vendors_table
from .api_production_employees import production_employees_create_sheet, update_production_employees_from_sheet, get_production_employees_table
from .api_assets_machines import machinery_create_sheet, update_machinery_from_sheet, get_machinery_table
from .api_inventory_items import inv_items_create_sheet, update_inv_items_from_sheet, get_inv_items_table
from .api_inv_batches import update_inv_batches_from_sheet, get_inv_batches_table

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('sheets/', views.sheets_view, name='sheets'),
    path('<slug:entity>/sheets/', views.entity_sheets_view, name='entity_sheets'),
    path('open-sheet/', views.open_sheet, name='open_sheet'),

    # Leads endpoints
    path('api/test/', api_leads.test_endpoint, name='test_endpoint'),
    path('api/leads_create-sheet/', api_leads.leads_create_sheet, name='api_leads_create_sheet'),
    path('api/create-sheet/', api_leads.leads_create_sheet, name='api_create_sheet'),
    path('api/update-leads/', api_leads.update_database_from_sheet, name='api_update_leads'),
    path('api/update-leads-from-sheet/', api_leads.update_leads_from_sheet, name='api_update_leads_from_sheet'),
    path('api/get-leads-table/', api_leads.get_leads_table, name='api_get_leads_table'),
    path('api/get-user-id/', api_leads.get_user_id, name='api_get_user_id'),

    # Products endpoints
    # path('api/create-products-sheet/', api_products.products_create_sheet, name='api_create_products_sheet'),
    # path('api/update-products/', api_products.update_products, name='api_update_products'),
    # path('api/get-products-table/', api_products.get_products_table, name='api_get_products_table'),
    # path('api/get-products-reference/', api_products.get_products_reference_data, name='api_get_products_reference'),
    # path('api/single-product/', api_products.single_product_operation, name='api_single_product'),
    # path('api/debug-vendor-lookup/', api_products.debug_vendor_lookup, name='api_debug_vendor_lookup'),

    path('api/create-products-sheet/', products_create_sheet, name='create_products_sheet'),
    path('api/update-products-from-sheet/', update_products_from_sheet, name='update_products_from_sheet'),
    path('api/get-products-table/', get_products_table, name='get_products_table'),
    # path("api/get-vendors-table/",get_vendors_table,name="get-vendors-table",),


    # Customers endpoints
    path('api/create-customer-sheet/', api_customers.customers_create_sheet, name='create_customer_sheet'),
    path('api/update-customers-from-sheet/', api_customers.update_customers_from_sheet, name='update_customers_from_sheet'),
    path('api/get-customers-table/', api_customers.get_customers_table, name='get_customers_table'),

    # Vendors endpoints
    path('api/create-vendor-sheet/', api_vendors.vendors_create_sheet, name='create_vendor_sheet'),
    path('api/update-vendors-from-sheet/', api_vendors.update_vendors_from_sheet, name='update_vendors_from_sheet'),
    path('api/get-vendors-table/', api_vendors.get_vendors_table, name='get_vendors_table'),


    # Production Employees endpoints
    path("api/update-production-employees-from-sheet/",api_production_employees.update_production_employees_from_sheet,name="update_production_employees_from_sheet",),
    path("api/get-production-employees-table/",api_production_employees.get_production_employees_table,name="get_production_employees_table",),
    path("api/create-production-employees-sheet/",api_production_employees.production_employees_create_sheet,name="production_employees_create_sheet",),

    # Assests Machines endpoints
    path("api/update-machinery-from-sheet/", api_assets_machines.update_machinery_from_sheet),
    path("api/get-machinery-table/",         api_assets_machines.get_machinery_table),
    path("api/create-machinery-sheet/",      api_assets_machines.machinery_create_sheet),

    # Inventory Items endpoints
    path('api/inv_items_create-sheet/',        api_inventory_items.inv_items_create_sheet, name='inv_items_create_sheet'),
    path('api/update-inv-items-from-sheet/',   api_inventory_items.update_inv_items_from_sheet, name='update_inv_items_from_sheet'),
    path('api/get-inv-items-table/',           api_inventory_items.get_inv_items_table, name='get_inv_items_table'),

    # Inventory Batches endpoints
    # path('api/inv_batches_create-sheet/',      api_inv_batches.inv_batches_create_sheet, name='inv_batches_create_sheet'),
    path('api/update-inv-batches-from-sheet/', api_inv_batches.update_inv_batches_from_sheet, name='update_inv_batches_from_sheet'),
    path('api/get-inv-batches-table/',         api_inv_batches.get_inv_batches_table, name='get_inv_batches_table'),
]