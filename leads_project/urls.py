from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

urlpatterns = [
    path('admin/', admin.site.urls),
    # Root now handled by leads.urls dashboard view
    # path('', RedirectView.as_view(url='/sheets/', permanent=True)),
    path('', include('leads.urls')),
] 