# -*- coding: utf-8 -*-
import json
import functools
from odoo import http
from odoo.http import request, Response
from odoo.exceptions import AccessDenied, ValidationError, UserError


def json_response(data, status=200):
    """Helper pour créer une réponse JSON"""
    return Response(
        json.dumps(data, ensure_ascii=False, default=str),
        status=status,
        content_type='application/json; charset=utf-8',
        headers={
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type, Authorization',
        }
    )


def error_response(message, status=400, code=None):
    """Helper pour créer une réponse d'erreur"""
    data = {
        'success': False,
        'error': {
            'message': message,
            'code': code or f'ERR_{status}'
        }
    }
    return json_response(data, status)


def success_response(data=None, message=None, status=200):
    """Helper pour créer une réponse de succès"""
    response_data = {'success': True}
    if message:
        response_data['message'] = message
    if data is not None:
        response_data['data'] = data
    return json_response(response_data, status)


def jwt_required(token_type=None):
    """
    Décorateur pour protéger les routes avec JWT
    token_type: 'admin', 'client', ou None (tous les types)
    """
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            auth_header = request.httprequest.headers.get('Authorization', '')

            if not auth_header.startswith('Bearer '):
                return error_response('Token d\'authentification requis', 401, 'UNAUTHORIZED')

            token = auth_header[7:]  # Enlever "Bearer "

            try:
                JWTToken = request.env['rossignol.jwt.token'].sudo()
                payload = JWTToken.verify_token(token)

                if token_type and payload.get('type') != token_type:
                    return error_response('Accès non autorisé', 403, 'FORBIDDEN')

                # Ajouter le payload au contexte
                request.jwt_payload = payload

                return func(*args, **kwargs)

            except AccessDenied as e:
                return error_response(str(e), 401, 'UNAUTHORIZED')
            except Exception as e:
                return error_response(f'Erreur d\'authentification: {str(e)}', 401, 'AUTH_ERROR')

        return wrapper
    return decorator


def handle_exceptions(func):
    """Décorateur pour gérer les exceptions de manière uniforme"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValidationError as e:
            return error_response(str(e), 400, 'VALIDATION_ERROR')
        except UserError as e:
            return error_response(str(e), 400, 'USER_ERROR')
        except AccessDenied as e:
            return error_response(str(e), 401, 'UNAUTHORIZED')
        except Exception as e:
            # Log l'erreur pour le débogage
            import logging
            _logger = logging.getLogger(__name__)
            _logger.exception("Erreur API non gérée")
            return error_response('Erreur interne du serveur', 500, 'INTERNAL_ERROR')
    return wrapper


class RossignolAPIController(http.Controller):
    """Contrôleur principal de l'API"""

    @http.route('/api/v1/health', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def health_check(self):
        """Vérifier l'état de l'API"""
        return success_response({
            'status': 'healthy',
            'version': '1.0.0',
            'service': 'Rossignol Booking API'
        })

    @http.route('/api/v1', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    def api_info(self):
        """Informations sur l'API"""
        return success_response({
            'name': 'Rossignol Booking API',
            'version': '1.0.0',
            'description': 'API de réservation pour Rossignol Karaoke',
            'endpoints': {
                'auth': '/api/v1/auth',
                'salles': '/api/v1/salles',
                'reservations': '/api/v1/reservations',
                'circonstances': '/api/v1/circonstances',
                'disponibilites': '/api/v1/disponibilites',
            }
        })

    @http.route('/api/v1/<path:path>', type='http', auth='none', methods=['OPTIONS'], csrf=False, cors='*')
    def options_handler(self, path=None):
        """Gérer les requêtes OPTIONS pour CORS"""
        return Response(
            '',
            status=204,
            headers={
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type, Authorization',
                'Access-Control-Max-Age': '86400',
            }
        )
