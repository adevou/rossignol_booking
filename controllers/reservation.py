# -*- coding: utf-8 -*-
import json
from datetime import datetime, timedelta
from odoo import http
from odoo.http import request
from odoo.exceptions import ValidationError
from .main import success_response, error_response, handle_exceptions, jwt_required
from odoo.addons.rossignol_booking.models.creneaux_hold import CreneauxHold


class ReservationController(http.Controller):
    """Contrôleur pour les réservations"""

    @http.route('/api/v1/reservations', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def create_reservation(self):
        """
        Créer une nouvelle réservation
        Body: {
            "salle_id": int,
            "client": { "prenoms": "...", "email": "...", "telephone": "...", "nom": "..." },
            "date_debut": "ISO 8601",
            "date_fin": "ISO 8601",
            "nb_personnes": int,
            "circonstance_id": int (optionnel),
            "demande_particuliere": str (optionnel)
        }
        """
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        # Validation des champs requis
        required_fields = ['salle_id', 'client', 'date_debut', 'date_fin', 'nb_personnes']
        missing_fields = [f for f in required_fields if f not in data]
        if missing_fields:
            return error_response(f'Champs requis manquants: {", ".join(missing_fields)}', 400)

        client_data = data.get('client', {})
        client_required = ['prenoms', 'email', 'telephone']
        client_missing = [f for f in client_required if not client_data.get(f)]
        if client_missing:
            return error_response(f'Informations client manquantes: {", ".join(client_missing)}', 400)

        # Vérification OTP (sedana_baileys) si activée
        if 'sedana.otp.verification' in request.env:
            Otp = request.env['sedana.otp.verification'].sudo()
            if Otp.is_otp_required():
                verification_token = data.get('verification_token')
                if not Otp.verify_booking_token(verification_token, client_data.get('telephone')):
                    return error_response(
                        'Vérification téléphone requise. Validez le code OTP avant de réserver.',
                        401,
                        'VERIFICATION_REQUIRED',
                    )

        # Parser les dates (convertir en datetime naïve pour Odoo)
        try:
            date_debut = datetime.fromisoformat(data['date_debut'].replace('Z', '+00:00'))
            date_fin = datetime.fromisoformat(data['date_fin'].replace('Z', '+00:00'))
            # Odoo attend des datetime naïves (sans timezone)
            if date_debut.tzinfo is not None:
                date_debut = date_debut.replace(tzinfo=None)
            if date_fin.tzinfo is not None:
                date_fin = date_fin.replace(tzinfo=None)
        except ValueError:
            return error_response('Format de date invalide (ISO 8601)', 400)

        # Vérifier la salle
        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(data['salle_id'])
        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée ou inactive', 404)

        # Vérifier la capacité
        nb_personnes = data['nb_personnes']
        if nb_personnes < salle.capacite_min or nb_personnes > salle.capacite_max:
            return error_response(
                f'Nombre de personnes invalide. La salle accepte de {salle.capacite_min} à {salle.capacite_max} personnes.',
                400
            )

        session_id = data.get('session_id')

        # Vérifier la disponibilité (réservations + verrous concurrents)
        if not CreneauxHold.is_available(
            request.env, salle.id, date_debut, date_fin, exclude_session_id=session_id
        ):
            return error_response('Ce créneau n\'est plus disponible', 409, 'CONFLICT')

        Reservation = request.env['rossignol.reservation'].sudo()

        # Créer ou récupérer le client
        Client = request.env['rossignol.client'].sudo()
        client = Client.find_or_create({
            'nom': client_data.get('nom', ''),
            'prenoms': client_data['prenoms'],
            'email': client_data['email'],
            'telephone': client_data['telephone'],
        })

        # Vérifier la circonstance si fournie
        circonstance_id = data.get('circonstance_id')
        if circonstance_id:
            Circonstance = request.env['rossignol.circonstance'].sudo()
            circonstance = Circonstance.browse(circonstance_id)
            if not circonstance.exists() or not circonstance.active:
                circonstance_id = False

        # Créer la réservation (contrainte DB = filet anti race condition)
        try:
            reservation = Reservation.create({
                'salle_id': salle.id,
                'client_id': client.id,
                'date_debut': date_debut,
                'date_fin': date_fin,
                'nb_personnes': nb_personnes,
                'circonstance_id': circonstance_id or False,
                'demande_particuliere': data.get('demande_particuliere', ''),
                'state': 'pending',
            })
        except ValidationError as exc:
            if session_id:
                CreneauxHold.release(salle.id, session_id)
            if 'disponible' in str(exc).lower() or 'conflit' in str(exc).lower():
                return error_response('Ce créneau n\'est plus disponible', 409, 'CONFLICT')
            raise

        if session_id:
            CreneauxHold.release(salle.id, session_id)

        request.env['rossignol.seed.messages'].sudo().notify_reservation_created(reservation)

        return success_response({
            'reservation': reservation.to_dict(),
            'message': 'Réservation créée avec succès. Vous recevrez une confirmation sous peu.'
        }, status=201)

    @http.route('/api/v1/reservations/<path:reference>', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_reservation_by_reference(self, reference):
        """Récupérer une réservation par sa référence"""
        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.search([('reference', '=', reference)], limit=1)

        if not reservation:
            return error_response('Réservation non trouvée', 404)

        return success_response({'reservation': reservation.to_dict()})

    @http.route('/api/v1/reservations/<path:reference>/cancel', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def cancel_reservation(self, reference):
        """Annuler une réservation"""
        try:
            data = json.loads(request.httprequest.data.decode('utf-8')) if request.httprequest.data else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            data = {}

        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.search([('reference', '=', reference)], limit=1)

        if not reservation:
            return error_response('Réservation non trouvée', 404)

        if reservation.state in ('done', 'cancelled'):
            return error_response('Cette réservation ne peut pas être annulée', 400)

        # Vérifier le délai d'annulation (48h avant)
        now = datetime.now()
        if reservation.date_debut - now < timedelta(hours=48):
            return success_response({
                'reservation': reservation.to_dict(),
                'warning': 'Annulation tardive : l\'acompte ne sera pas remboursé'
            })

        reservation.write({
            'state': 'cancelled',
            'date_annulation': now,
            'motif_annulation': data.get('motif', 'Annulation par le client')
        })
        request.env['rossignol.seed.messages'].sudo().notify_reservation_cancelled(reservation)

        return success_response({
            'reservation': reservation.to_dict(),
            'message': 'Réservation annulée avec succès'
        })

    @http.route('/api/v1/circonstances', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_circonstances(self):
        """Récupérer la liste des circonstances"""
        Circonstance = request.env['rossignol.circonstance'].sudo()
        circonstances = Circonstance.search([('active', '=', True)])

        return success_response({
            'circonstances': [c.to_dict() for c in circonstances]
        })

    # Routes Client (authentifié)
    @http.route('/api/v1/client/reservations', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='client')
    @handle_exceptions
    def get_client_reservations(self):
        """Récupérer les réservations du client connecté"""
        payload = request.jwt_payload
        client_id = payload.get('client_id')

        Reservation = request.env['rossignol.reservation'].sudo()
        reservations = Reservation.search([
            ('client_id', '=', client_id)
        ], order='date_debut desc')

        return success_response({
            'reservations': [r.to_dict() for r in reservations],
            'count': len(reservations)
        })

    # Routes Admin
    @http.route('/api/v1/admin/reservations', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_all_reservations(self):
        """Récupérer toutes les réservations (admin)"""
        params = request.params

        domain = []

        # Filtres
        if params.get('state'):
            domain.append(('state', '=', params['state']))

        if params.get('salle_id'):
            domain.append(('salle_id', '=', int(params['salle_id'])))

        if params.get('date_debut'):
            try:
                date_debut = datetime.strptime(params['date_debut'], '%Y-%m-%d')
                domain.append(('date_debut', '>=', date_debut))
            except ValueError:
                pass

        if params.get('date_fin'):
            try:
                date_fin = datetime.strptime(params['date_fin'], '%Y-%m-%d')
                domain.append(('date_fin', '<=', date_fin))
            except ValueError:
                pass

        # Pagination
        limit = min(int(params.get('limit', 50)), 100)
        offset = int(params.get('offset', 0))

        Reservation = request.env['rossignol.reservation'].sudo()
        total = Reservation.search_count(domain)
        reservations = Reservation.search(domain, limit=limit, offset=offset, order='date_debut desc')

        return success_response({
            'reservations': [r.to_dict() for r in reservations],
            'pagination': {
                'total': total,
                'limit': limit,
                'offset': offset,
                'has_more': offset + limit < total
            }
        })

    @http.route('/api/v1/admin/reservations/<int:reservation_id>', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_reservation(self, reservation_id):
        """Récupérer une réservation par ID (admin)"""
        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.browse(reservation_id)

        if not reservation.exists():
            return error_response('Réservation non trouvée', 404)

        return success_response({'reservation': reservation.to_dict()})

    @http.route('/api/v1/admin/reservations/<int:reservation_id>/confirm', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def confirm_reservation(self, reservation_id):
        """Confirmer une réservation (admin)"""
        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.browse(reservation_id)

        if not reservation.exists():
            return error_response('Réservation non trouvée', 404)

        reservation.action_confirm()

        return success_response({
            'reservation': reservation.to_dict(),
            'message': 'Réservation confirmée avec succès'
        })

    @http.route('/api/v1/admin/reservations/<int:reservation_id>/cancel', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def admin_cancel_reservation(self, reservation_id):
        """Annuler une réservation (admin)"""
        try:
            data = json.loads(request.httprequest.data.decode('utf-8')) if request.httprequest.data else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            data = {}

        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.browse(reservation_id)

        if not reservation.exists():
            return error_response('Réservation non trouvée', 404)

        reservation.write({
            'motif_annulation': data.get('motif', 'Annulation par l\'administrateur')
        })
        reservation.action_cancel()

        return success_response({
            'reservation': reservation.to_dict(),
            'message': 'Réservation annulée avec succès'
        })

    @http.route('/api/v1/admin/reservations/<int:reservation_id>/done', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def mark_reservation_done(self, reservation_id):
        """Marquer une réservation comme terminée (admin)"""
        Reservation = request.env['rossignol.reservation'].sudo()
        reservation = Reservation.browse(reservation_id)

        if not reservation.exists():
            return error_response('Réservation non trouvée', 404)

        reservation.action_done()

        return success_response({
            'reservation': reservation.to_dict(),
            'message': 'Réservation marquée comme terminée'
        })

    @http.route('/api/v1/admin/dashboard', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def get_dashboard(self):
        """Récupérer les statistiques du dashboard (admin)"""
        Reservation = request.env['rossignol.reservation'].sudo()
        Client = request.env['rossignol.client'].sudo()
        Salle = request.env['rossignol.salle'].sudo()

        today = datetime.now().date()
        start_of_month = today.replace(day=1)
        start_of_week = today - timedelta(days=today.weekday())

        # Statistiques globales
        total_reservations = Reservation.search_count([])
        reservations_pending = Reservation.search_count([('state', '=', 'pending')])
        reservations_confirmed = Reservation.search_count([('state', '=', 'confirmed')])
        reservations_today = Reservation.search_count([
            ('date_debut', '>=', datetime.combine(today, datetime.min.time())),
            ('date_debut', '<', datetime.combine(today + timedelta(days=1), datetime.min.time())),
            ('state', 'not in', ['cancelled'])
        ])

        # Revenus
        reservations_month = Reservation.search([
            ('date_debut', '>=', datetime.combine(start_of_month, datetime.min.time())),
            ('state', '=', 'done')
        ])
        revenus_mois = sum(r.montant_total for r in reservations_month)

        # Clients
        total_clients = Client.search_count([])
        nouveaux_clients_mois = Client.search_count([
            ('create_date', '>=', datetime.combine(start_of_month, datetime.min.time()))
        ])

        # Salles
        salles = Salle.search([('active', '=', True)])
        salles_stats = []
        for salle in salles:
            reservations_salle = Reservation.search_count([
                ('salle_id', '=', salle.id),
                ('state', 'not in', ['cancelled']),
                ('date_debut', '>=', datetime.combine(start_of_month, datetime.min.time()))
            ])
            salles_stats.append({
                'id': salle.id,
                'name': salle.name,
                'reservations_mois': reservations_salle
            })

        return success_response({
            'reservations': {
                'total': total_reservations,
                'pending': reservations_pending,
                'confirmed': reservations_confirmed,
                'today': reservations_today
            },
            'revenus': {
                'mois': revenus_mois
            },
            'clients': {
                'total': total_clients,
                'nouveaux_mois': nouveaux_clients_mois
            },
            'salles': salles_stats
        })
