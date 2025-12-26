# -*- coding: utf-8 -*-
import json
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessDenied
from .main import success_response, error_response, handle_exceptions, jwt_required


class AuthController(http.Controller):
    """Contrôleur d'authentification"""

    @http.route('/api/v1/auth/login', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def login(self):
        """
        Connexion administrateur
        Body: { "login": "...", "password": "..." }
        """
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        login = data.get('login')
        password = data.get('password')

        if not login or not password:
            return error_response('Login et mot de passe requis', 400)

        try:
            # Authentifier l'utilisateur
            uid = request.session.authenticate(request.db, login, password)
            if not uid:
                return error_response('Identifiants invalides', 401)

            user = request.env['res.users'].sudo().browse(uid)

            # Générer le token JWT
            JWTToken = request.env['rossignol.jwt.token'].sudo()
            token = JWTToken.create_admin_token(
                user,
                ip_address=request.httprequest.remote_addr,
                user_agent=request.httprequest.user_agent.string if request.httprequest.user_agent else None
            )

            return success_response({
                'token': token,
                'token_type': 'Bearer',
                'expires_in': 86400,
                'user': {
                    'id': user.id,
                    'login': user.login,
                    'name': user.name,
                    'email': user.email or user.login,
                }
            })

        except AccessDenied:
            return error_response('Identifiants invalides', 401)

    @http.route('/api/v1/auth/register', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def register_client(self):
        """
        Inscription client
        Body: { "prenoms": "...", "email": "...", "telephone": "...", "nom": "..." }
        """
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        # Validation des champs requis
        required_fields = ['prenoms', 'email', 'telephone']
        missing_fields = [f for f in required_fields if not data.get(f)]
        if missing_fields:
            return error_response(f'Champs requis manquants: {", ".join(missing_fields)}', 400)

        Client = request.env['rossignol.client'].sudo()

        # Vérifier si le client existe déjà
        existing = Client.search([
            '|',
            ('email', '=ilike', data['email']),
            ('telephone', '=', data['telephone'])
        ], limit=1)

        if existing:
            # Client existant, générer un nouveau token
            client = existing
        else:
            # Créer un nouveau client
            client = Client.create({
                'nom': data.get('nom', ''),
                'prenoms': data['prenoms'],
                'email': data['email'],
                'telephone': data['telephone'],
            })

        # Générer le token JWT
        JWTToken = request.env['rossignol.jwt.token'].sudo()
        token = JWTToken.create_client_token(
            client,
            ip_address=request.httprequest.remote_addr,
            user_agent=request.httprequest.user_agent.string if request.httprequest.user_agent else None
        )

        return success_response({
            'token': token,
            'token_type': 'Bearer',
            'expires_in': 604800,
            'client': client.to_dict(),
            'is_new': not existing
        }, status=201 if not existing else 200)

    @http.route('/api/v1/auth/client/login', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def login_client(self):
        """
        Connexion client par email ou téléphone
        Body: { "identifier": "email ou telephone" }
        Un code de vérification serait normalement envoyé par SMS/email
        Pour simplifier, on génère directement le token
        """
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        identifier = data.get('identifier')
        if not identifier:
            return error_response('Email ou téléphone requis', 400)

        Client = request.env['rossignol.client'].sudo()
        client = Client.search([
            '|',
            ('email', '=ilike', identifier),
            ('telephone', '=', identifier)
        ], limit=1)

        if not client:
            return error_response('Client non trouvé', 404)

        # Générer le token JWT
        JWTToken = request.env['rossignol.jwt.token'].sudo()
        token = JWTToken.create_client_token(
            client,
            ip_address=request.httprequest.remote_addr,
            user_agent=request.httprequest.user_agent.string if request.httprequest.user_agent else None
        )

        return success_response({
            'token': token,
            'token_type': 'Bearer',
            'expires_in': 604800,
            'client': client.to_dict()
        })

    @http.route('/api/v1/auth/me', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required()
    @handle_exceptions
    def get_current_user(self):
        """Récupérer les informations de l'utilisateur connecté"""
        payload = request.jwt_payload

        if payload.get('type') == 'admin':
            user = request.env['res.users'].sudo().browse(payload.get('user_id'))
            if not user.exists():
                return error_response('Utilisateur non trouvé', 404)
            return success_response({
                'type': 'admin',
                'user': {
                    'id': user.id,
                    'login': user.login,
                    'name': user.name,
                    'email': user.email or user.login,
                }
            })
        else:
            client = request.env['rossignol.client'].sudo().browse(payload.get('client_id'))
            if not client.exists():
                return error_response('Client non trouvé', 404)
            return success_response({
                'type': 'client',
                'client': client.to_dict()
            })

    @http.route('/api/v1/auth/logout', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required()
    @handle_exceptions
    def logout(self):
        """Déconnexion - révoquer le token actuel"""
        auth_header = request.httprequest.headers.get('Authorization', '')
        token = auth_header[7:]  # Enlever "Bearer "

        JWTToken = request.env['rossignol.jwt.token'].sudo()
        token_record = JWTToken.search([('token', '=', token)], limit=1)
        if token_record:
            token_record.revoke()

        return success_response(message='Déconnexion réussie')

    @http.route('/api/v1/auth/refresh', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required()
    @handle_exceptions
    def refresh_token(self):
        """Rafraîchir le token"""
        payload = request.jwt_payload
        auth_header = request.httprequest.headers.get('Authorization', '')
        old_token = auth_header[7:]

        JWTToken = request.env['rossignol.jwt.token'].sudo()

        # Révoquer l'ancien token
        old_token_record = JWTToken.search([('token', '=', old_token)], limit=1)
        if old_token_record:
            old_token_record.revoke()

        # Créer un nouveau token
        if payload.get('type') == 'admin':
            user = request.env['res.users'].sudo().browse(payload.get('user_id'))
            token = JWTToken.create_admin_token(
                user,
                ip_address=request.httprequest.remote_addr,
                user_agent=request.httprequest.user_agent.string if request.httprequest.user_agent else None
            )
            expires_in = 86400
        else:
            client = request.env['rossignol.client'].sudo().browse(payload.get('client_id'))
            token = JWTToken.create_client_token(
                client,
                ip_address=request.httprequest.remote_addr,
                user_agent=request.httprequest.user_agent.string if request.httprequest.user_agent else None
            )
            expires_in = 604800

        return success_response({
            'token': token,
            'token_type': 'Bearer',
            'expires_in': expires_in
        })
