from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()

from .model_definitions import *
 
# Note: All model definitions are in model_definitions.py
# This file is kept for Django's model discovery mechanism 