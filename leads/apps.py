from django.apps import AppConfig

class LeadsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'leads'
 
    def ready(self):
        # Import models from model_definitions
        from . import model_definitions 