from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.conf import settings
import json
from datetime import datetime
from django.contrib.auth.hashers import check_password
from django.contrib.auth import get_user_model
import logging
from rest_framework.decorators import api_view
from rest_framework.response import Response
from django.db import connection
import traceback

logger = logging.getLogger(__name__)
User = get_user_model()

def add_cors_headers(response):
    """Add CORS headers to response"""
    response['Access-Control-Allow-Origin'] = '*'
    response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    response['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Requested-With'
    return response

def column_to_letter(column):
    """Convert a column number to a letter (0 = A, 1 = B, etc.)"""
    result = ""
    while column >= 0:
        result = chr(column % 26 + 65) + result
        column = column // 26 - 1
    return result

def get_all_user_ids():
    """Get all user IDs from the MySQL database"""
    try:
        with connection.cursor() as cursor:
            user_table = User._meta.db_table
            cursor.execute(f"SELECT id FROM {user_table}")
            user_ids = [str(row[0]) for row in cursor.fetchall()]
            logger.info(f"Found user IDs: {user_ids}")
            return user_ids
    except Exception as e:
        logger.error(f"Error fetching user IDs: {str(e)}")
        logger.error(f"Error traceback: {traceback.format_exc()}")
        return []

@csrf_exempt
@api_view(['GET', 'OPTIONS'])
def test_endpoint(request):
    """Simple test endpoint to verify API is working"""
    if request.method == 'OPTIONS':
        response = Response({'success': True})
        return add_cors_headers(response)
    
    try:
        response = Response({
            'success': True, 
            'message': 'API is working!',
            'method': request.method,
            'headers': dict(request.headers),
            'ngrok_url': getattr(settings, 'NGROK_URL', 'Not configured')
        })
        return add_cors_headers(response)
    except Exception as e:
        response = Response({
            'success': False, 
            'error': str(e)
        }, status=500)
        return add_cors_headers(response)

@csrf_exempt
@api_view(['POST', 'OPTIONS'])
def get_user_id(request):
    """Authentication endpoint - used by all Apps Scripts"""
    if request.method == 'OPTIONS':
        response = Response({'success': True})
        return add_cors_headers(response)
    try:
        data = request.data
        email = data.get('email')
        password = data.get('password')
        
        if not email or not password:
            return add_cors_headers(Response({
                'success': False, 
                'error': 'Email and password required.'
            }, status=400))
        
        try:
            user = User.objects.get(email=email)
            # Accept either a Django-hashed password or a plaintext match (legacy records)
            if user.password == password or check_password(password, user.password):
                return add_cors_headers(Response({
                    'success': True, 
                    'user_id': user.id,
                    'username': user.username if hasattr(user, 'username') else email
                }))
            else:
                return add_cors_headers(Response({
                    'success': False, 
                    'error': 'Invalid password.'
                }, status=401))
        except User.DoesNotExist:
            return add_cors_headers(Response({
                'success': False, 
                'error': 'User not found.'
            }, status=404))
    except Exception as e:
        logger.error(f"Authentication error: {str(e)}")
        return add_cors_headers(Response({
            'success': False, 
            'error': str(e)
        }, status=500))

@csrf_exempt
@api_view(['GET', 'OPTIONS'])
def api_status(request):
    """API status and configuration endpoint"""
    if request.method == 'OPTIONS':
        response = Response({'success': True})
        return add_cors_headers(response)
    
    try:
        # Get available endpoints
        from django.urls import get_resolver
        resolver = get_resolver()
        
        status_info = {
            'success': True,
            'api_version': '1.0',
            'django_version': '4.2+',
            'debug_mode': settings.DEBUG,
            'database': 'MySQL',
            'ngrok_url': getattr(settings, 'NGROK_URL', 'Not configured'),
            'available_entities': [
                'leads', 'products', 'customers', 'vendors', 
                'employees', 'machinery', 'inventory', 'batches'
            ]
        }
        
        response = Response(status_info)
        return add_cors_headers(response)
    except Exception as e:
        response = Response({
            'success': False, 
            'error': str(e)
        }, status=500)
        return add_cors_headers(response)
