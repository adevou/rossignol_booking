# -*- coding: utf-8 -*-
import os
import json
import functools
import re
from odoo import http
from odoo.http import request, Response
from odoo.exceptions import AccessDenied, ValidationError, UserError


class CORSManager:
    """
    Gestionnaire centralisé des headers CORS.
    - En dev: tout ouvert (configurable via RUNNING_ENV)
    - En staging/prod: whitelist par domaine depuis ir.config_parameter
    """
    
    # Cache des origins autorisées
    _allowed_origins = None
    
    # Patterns regex pour origins wildcards
    WILDCARD_PATTERNS = [
        r'^https?://(www\.)?rossignol-karaoke\.com$',
        r'^https?://rossignol-karaoke\.com$',
    ]
    
    @classmethod
    def get_allowed_origins(cls, config=None):
        """Récupère la liste des origins autorisées"""
        if cls._allowed_origins is not None:
            return cls._allowed_origins
        
        origins = set()
        
        # 1. Via ir.config_parameter (priorité haute)
        if config:
            param_value = config.sudo().get_param('cors_allowed_origins', '')
            if param_value:
                origins.update(o.strip() for o in param_value.split(',') if o.strip())
        
        # 2. Via variable d'environnement (fallback, pour Docker)
        env_origins = os.environ.get('CORS_ALLOWED_ORIGINS', '')
        if env_origins:
            origins.update(o.strip() for o in env_origins.split(',') if o.strip())
        
        # 3. Mode développement (tout ouvrir si flag présent)
        if os.environ.get('CORS_ALLOW_ALL') == 'true':
            origins.add('*')  # Signal pour mode wildcard
        
        cls._allowed_origins = origins
        return origins
    
    @classmethod
    def is_origin_allowed(cls, origin, config=None):
        """Vérifie si une origin est autorisée"""
        if not origin:
            return False
        
        allowed = cls.get_allowed_origins(config)
        
        # Mode wildcard *
        if '*' in allowed:
            return True
        
        # Vérification exacte
        if origin in allowed:
            return True
        
        # Vérification patterns wildcards (ex: *.example.com)
        for pattern_str in allowed:
            if '*' in pattern_str:
                pattern = pattern_str.replace('.', r'\.').replace('*', r'.*')
                if re.match(pattern, origin):
                    return True
        
        return False
    
    @classmethod
    def get_cors_headers(cls, request_obj, config=None):
        """Génère les headers CORS selon l'origin de la requête"""
        origin = request_obj.httprequest.headers.get('Origin', '')
        allowed = cls.get_allowed_origins(config)
        
        # Mode développement: tout ouvrir
        if '*' in allowed or os.environ.get('RUNNING_ENV') == 'development':
            return {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Requested-With',
                'Access-Control-Max-Age': '86400',
                'Access-Control-Allow-Credentials': 'false',
            }
        
        # Vérification de l'origin
        if not cls.is_origin_allowed(origin, config):
            return {}
        
        max_age = int(os.environ.get('CORS_MAX_AGE', '86400'))
        
        return {
            'Access-Control-Allow-Origin': origin,
            'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Requested-With',
            'Access-Control-Max-Age': str(max_age),
            'Access-Control-Allow-Credentials': 'true',
        }
    
    @classmethod
    def clear_cache(cls):
        """Clear le cache (utile après mise à jour config)"""
        cls._allowed_origins = None


def json_response(data, status=200, request_obj=None):
    """Helper pour créer une réponse JSON avec CORS headers"""
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Requested-With',
    }
    
    # Ajout headers CORS
    if request_obj:
        cors_headers = CORSManager.get_cors_headers(request_obj)
        headers.update(cors_headers)
    
    return Response(
        json.dumps(data, ensure_ascii=False, default=str),
        status=status,
        headers=headers
    )


def error_response(message, status=400, code=None, request_obj=None):
    """Helper pour créer une réponse d'erreur avec CORS"""
    data = {
        'success': False,
        'error': {
            'message': message,
            'code': code or f'ERR_{status}'
        }
    }
    return json_response(data, status, request_obj)


def success_response(data=None, message=None, status=200, request_obj=None):
    """Helper pour créer une réponse de succès avec CORS"""
    response_data = {'success': True}
    if message:
        response_data['message'] = message
    if data is not None:
        response_data['data'] = data
    return json_response(response_data, status, request_obj)


def jwt_required(token_type=None, allow_public=False):
    """
    Décorateur pour protéger les routes avec JWT
    token_type: 'admin', 'client', ou None (tous les types)
    allow_public: si True, la route reste accessible sans auth (pour vérifier l'origin CORS)
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            # Récupérer le request depuis args
            req = None
            for arg in args:
                if isinstance(arg, http.HttpRequest):
                    req = arg
                    break
            
            if not req:
                req = request
            
            # Si allow_public et pas de token, on continue (mais avec CORS check)
            auth_header = req.httprequest.headers.get('Authorization', '')
            
            if not auth_header and allow_public:
                # Vérifier quand même le CORS
                if not CORSManager.is_origin_allowed(req.httprequest.headers.get('Origin', '')):
                    return error_response('Origin non autorisée', 403, 'FORBIDDEN', req)
                # Ajouter le payload au contexte (vide)
                req.jwt_payload = None
                return func(*args, **kwargs)
            
            if not auth_header.startswith('Bearer '):
                return error_response('Token d\'authentification requis', 401, 'UNAUTHORIZED', req)

            token = auth_header[7:]  # Enlever "Bearer "

            try:
                JWTToken = request.env['rossignol.jwt.token'].sudo()
                payload = JWTToken.verify_token(token)

                if token_type and payload.get('type') != token_type:
                    return error_response('Accès non autorisé', 403, 'FORBIDDEN', req)

                # Ajouter le payload au contexte
                request.jwt_payload = payload

                return func(*args, **kwargs)

            except AccessDenied as e:
                return error_response(str(e), 401, 'UNAUTHORIZED', req)
            except Exception as e:
                return error_response(f'Erreur d\'authentification: {str(e)}', 401, 'AUTH_ERROR', req)

        return wrapper
    return decorator


def handle_exceptions(func):
    """Décorateur pour gérer les exceptions de manière uniforme avec CORS"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValidationError as e:
            return error_response(str(e), 400, 'VALIDATION_ERROR', request)
        except UserError as e:
            return error_response(str(e), 400, 'USER_ERROR', request)
        except AccessDenied as e:
            return error_response(str(e), 401, 'UNAUTHORIZED', request)
        except Exception as e:
            # Log l'erreur pour le débogage
            import logging
            _logger = logging.getLogger(__name__)
            _logger.exception("Erreur API non gérée")
            return error_response('Erreur interne du serveur', 500, 'INTERNAL_ERROR', request)
    return wrapper


class RossignolAPIController(http.Controller):
    """Contrôleur principal de l'API avec CORS intelligent"""
    
    # Enable CORS for public endpoints by default
    @http.route('/api/v1/health', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def health_check(self):
        """Vérifier l'état de l'API"""
        return success_response({
            'status': 'healthy',
            'version': '1.0.0',
            'service': 'Rossignol Booking API',
            'cors_enabled': True,
        }, request_obj=request)

    @http.route('/api/v1', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def api_info(self):
        """Informations sur l'API"""
        return success_response({
            'name': 'Rossignol Booking API',
            'version': '1.0.0',
            'description': 'API de réservation pour Rossignol Karaoke',
            'cors_policy': {
                'mode': os.environ.get('RUNNING_ENV', 'development'),
                'allow_credentials': os.environ.get('RUNNING_ENV') != 'development',
            },
            'endpoints': {
                'auth': '/api/v1/auth',
                'salles': '/api/v1/salles',
                'reservations': '/api/v1/reservations',
                'circonstances': '/api/v1/circonstances',
                'disponibilites': '/api/v1/disponibilites',
            }
        }, request_obj=request)

    @http.route('/api/v1/cors/status', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def cors_status(self):
        """Obtenir le statut CORS actuel (utile pour debug)"""
        config = request.env['ir.config_parameter']
        origin = request.httprequest.headers.get('Origin', '')
        
        allowed_origins = CORSManager.get_allowed_origins(config)
        is_allowed = CORSManager.is_origin_allowed(origin, config)
        
        return success_response({
            'current_origin': origin,
            'is_allowed': is_allowed,
            'allowed_origins': list(allowed_origins) if '*' not in allowed_origins else ['*'],
            'mode': os.environ.get('RUNNING_ENV', 'development'),
            'credentials_allowed': os.environ.get('RUNNING_ENV') != 'development',
        }, request_obj=request)

    @http.route('/api/v1/admin/cors/config', type='http', auth='user', methods=['GET'], csrf=False, cors='*')
    def get_cors_config(self):
        """Récupérer la config CORS (admin only)"""
        if not request.env.user._is_admin():
            return error_response('Accès admin requis', 403, 'ADMIN_REQUIRED', request)
        
        config = request.env['ir.config_parameter']
        return success_response({
            'allowed_origins': config.sudo().get_param('cors_allowed_origins', ''),
            'env_origins': os.environ.get('CORS_ALLOWED_ORIGINS', ''),
            'mode': os.environ.get('RUNNING_ENV', 'development'),
            'max_age': os.environ.get('CORS_MAX_AGE', '86400'),
        }, request_obj=request)

    @http.route('/api/v1/admin/cors/config', type='http', auth='user', methods=['POST'], csrf=False, cors='*')
    def update_cors_config(self):
        """Mettre à jour la config CORS (admin only)"""
        if not request.env.user._is_admin():
            return error_response('Accès admin requis', 403, 'ADMIN_REQUIRED', request)
        
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except:
            data = {}
        
        config = request.env['ir.config_parameter']
        
        # Valider les origins
        origins = data.get('allowed_origins', '')
        if origins:
            # Vérifier le format des URLs
            origin_list = [o.strip() for o in origins.split(',') if o.strip()]
            for origin in origin_list:
                if not re.match(r'^https?://', origin):
                    return error_response(f'Origin invalide: {origin}. Doit commencer par http:// ou https://', 400, 'INVALID_ORIGIN', request)
            
            config.sudo().set_param('cors_allowed_origins', origins)
        
        # Clear le cache pour prendre en compte les changements
        CORSManager.clear_cache()
        
        return success_response({
            'message': 'Configuration CORS mise à jour',
            'new_origins': origins,
        }, request_obj=request)

    @http.route('/api/v1/<path:path>', type='http', auth='none', methods=['OPTIONS'], csrf=False, cors='*')
    def options_handler(self, path=None):
        """Gérer les requêtes OPTIONS pour CORS preflight"""
        origin = request.httprequest.headers.get('Origin', '')
        
        # Vérifier l'origin
        if not CORSManager.is_origin_allowed(origin):
            return Response('', status=403)
        
        headers = CORSManager.get_cors_headers(request)
        headers['Content-Length'] = '0'
        headers['Content-Type'] = 'text/plain'
        
        return Response('', status=204, headers=headers)
