# -*- coding: utf-8 -*-
import json
from odoo import http
from odoo.http import request
from .main import success_response, error_response, handle_exceptions, jwt_required


class ClientController(http.Controller):
    """Contrôleur pour les clients"""

    @http.route('/api/v1/client/profile', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='client')
    @handle_exceptions
    def get_profile(self):
        """Récupérer le profil du client connecté"""
        payload = request.jwt_payload
        client_id = payload.get('client_id')

        Client = request.env['rossignol.client'].sudo()
        client = Client.browse(client_id)

        if not client.exists():
            return error_response('Client non trouvé', 404)

        return success_response({'client': client.to_dict()})

    @http.route('/api/v1/client/profile', type='http', auth='none', methods=['PUT'], csrf=False, cors='*')
    @jwt_required(token_type='client')
    @handle_exceptions
    def update_profile(self):
        """Mettre à jour le profil du client connecté"""
        payload = request.jwt_payload
        client_id = payload.get('client_id')

        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        Client = request.env['rossignol.client'].sudo()
        client = Client.browse(client_id)

        if not client.exists():
            return error_response('Client non trouvé', 404)

        update_vals = {}
        allowed_fields = ['nom', 'prenoms', 'email', 'telephone']
        for field in allowed_fields:
            if field in data:
                update_vals[field] = data[field]

        if update_vals:
            client.write(update_vals)

        return success_response({
            'client': client.to_dict(),
            'message': 'Profil mis à jour avec succès'
        })

    # Routes Admin
    @http.route('/api/v1/admin/clients', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_all_clients(self):
        """Récupérer tous les clients (admin)"""
        params = request.params

        domain = []

        # Recherche
        if params.get('search'):
            search_term = params['search']
            domain = [
                '|', '|', '|',
                ('prenoms', 'ilike', search_term),
                ('nom', 'ilike', search_term),
                ('email', 'ilike', search_term),
                ('telephone', 'ilike', search_term),
            ]

        # Pagination
        limit = min(int(params.get('limit', 50)), 100)
        offset = int(params.get('offset', 0))

        Client = request.env['rossignol.client'].sudo()
        total = Client.search_count(domain)
        clients = Client.search(domain, limit=limit, offset=offset, order='create_date desc')

        return success_response({
            'clients': [c.to_dict() for c in clients],
            'pagination': {
                'total': total,
                'limit': limit,
                'offset': offset,
                'has_more': offset + limit < total
            }
        })

    @http.route('/api/v1/admin/clients/<int:client_id>', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_client(self, client_id):
        """Récupérer un client par ID (admin)"""
        Client = request.env['rossignol.client'].sudo()
        client = Client.browse(client_id)

        if not client.exists():
            return error_response('Client non trouvé', 404)

        # Récupérer les réservations du client
        Reservation = request.env['rossignol.reservation'].sudo()
        reservations = Reservation.search([
            ('client_id', '=', client_id)
        ], order='date_debut desc', limit=10)

        client_data = client.to_dict()
        client_data['reservations_recentes'] = [r.to_dict() for r in reservations]

        return success_response({'client': client_data})

    @http.route('/api/v1/admin/clients/<int:client_id>', type='http', auth='none', methods=['PUT'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def update_client(self, client_id):
        """Mettre à jour un client (admin)"""
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        Client = request.env['rossignol.client'].sudo()
        client = Client.browse(client_id)

        if not client.exists():
            return error_response('Client non trouvé', 404)

        update_vals = {}
        allowed_fields = ['nom', 'prenoms', 'email', 'telephone']
        for field in allowed_fields:
            if field in data:
                update_vals[field] = data[field]

        if update_vals:
            client.write(update_vals)

        return success_response({
            'client': client.to_dict(),
            'message': 'Client mis à jour avec succès'
        })

    @http.route('/api/v1/admin/clients/<int:client_id>/reservations', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_client_reservations(self, client_id):
        """Récupérer toutes les réservations d'un client (admin)"""
        Client = request.env['rossignol.client'].sudo()
        client = Client.browse(client_id)

        if not client.exists():
            return error_response('Client non trouvé', 404)

        Reservation = request.env['rossignol.reservation'].sudo()
        reservations = Reservation.search([
            ('client_id', '=', client_id)
        ], order='date_debut desc')

        return success_response({
            'client': client.to_dict(),
            'reservations': [r.to_dict() for r in reservations],
            'count': len(reservations)
        })
