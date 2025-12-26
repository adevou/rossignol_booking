# -*- coding: utf-8 -*-
import json
from datetime import datetime, timedelta
from odoo import http
from odoo.http import request
from .main import success_response, error_response, handle_exceptions, jwt_required


class SalleController(http.Controller):
    """Contrôleur pour les salles"""

    @http.route('/api/v1/salles', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_salles(self):
        """Récupérer la liste des salles actives"""
        Salle = request.env['rossignol.salle'].sudo()
        salles = Salle.search([('active', '=', True)])

        return success_response({
            'salles': [salle.to_dict() for salle in salles],
            'count': len(salles)
        })

    @http.route('/api/v1/salles/<int:salle_id>', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_salle(self, salle_id):
        """Récupérer les détails d'une salle"""
        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée', 404)

        return success_response({'salle': salle.to_dict()})

    @http.route('/api/v1/salles/<int:salle_id>/disponibilites', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_salle_disponibilites(self, salle_id):
        """Récupérer les disponibilités d'une salle"""
        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée', 404)

        disponibilites = [d.to_dict() for d in salle.disponibilite_ids.filtered(lambda d: d.active)]

        return success_response({
            'salle_id': salle_id,
            'disponibilites': disponibilites
        })

    @http.route('/api/v1/salles/<int:salle_id>/creneaux', type='http', auth='none', methods=['GET'], csrf=False, cors='*')
    @handle_exceptions
    def get_salle_creneaux(self, salle_id):
        """
        Récupérer les créneaux disponibles pour une salle sur une période
        Query params: date_debut, date_fin (format: YYYY-MM-DD)
        """
        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée', 404)

        # Récupérer les paramètres de date
        date_debut_str = request.params.get('date_debut')
        date_fin_str = request.params.get('date_fin')

        if not date_debut_str:
            date_debut = datetime.now().date()
        else:
            try:
                date_debut = datetime.strptime(date_debut_str, '%Y-%m-%d').date()
            except ValueError:
                return error_response('Format de date invalide (YYYY-MM-DD)', 400)

        if not date_fin_str:
            date_fin = date_debut + timedelta(days=7)
        else:
            try:
                date_fin = datetime.strptime(date_fin_str, '%Y-%m-%d').date()
            except ValueError:
                return error_response('Format de date invalide (YYYY-MM-DD)', 400)

        if date_fin <= date_debut:
            return error_response('La date de fin doit être après la date de début', 400)

        if (date_fin - date_debut).days > 31:
            return error_response('La période ne peut pas dépasser 31 jours', 400)

        # Récupérer les réservations existantes
        Reservation = request.env['rossignol.reservation'].sudo()
        reservations = Reservation.search([
            ('salle_id', '=', salle_id),
            ('state', 'not in', ['cancelled']),
            ('date_debut', '>=', datetime.combine(date_debut, datetime.min.time())),
            ('date_fin', '<=', datetime.combine(date_fin, datetime.max.time())),
        ])

        # Récupérer les fermetures exceptionnelles
        Fermeture = request.env['rossignol.fermeture'].sudo()
        fermetures = Fermeture.search([
            '|',
            ('salle_id', '=', salle_id),
            ('salle_id', '=', False),
            ('date_debut', '<=', datetime.combine(date_fin, datetime.max.time())),
            ('date_fin', '>=', datetime.combine(date_debut, datetime.min.time())),
            ('active', '=', True),
        ])

        # Construire la liste des créneaux occupés
        creneaux_occupes = []
        for res in reservations:
            creneaux_occupes.append({
                'date_debut': res.date_debut.isoformat(),
                'date_fin': res.date_fin.isoformat(),
                'type': 'reservation',
                'reference': res.reference
            })

        for fermeture in fermetures:
            creneaux_occupes.append({
                'date_debut': fermeture.date_debut.isoformat(),
                'date_fin': fermeture.date_fin.isoformat(),
                'type': 'fermeture',
                'motif': fermeture.name
            })

        # Récupérer les horaires d'ouverture
        disponibilites = {
            int(d.jour_semaine): {
                'heure_ouverture': d.heure_ouverture,
                'heure_fermeture': d.heure_fermeture,
            }
            for d in salle.disponibilite_ids.filtered(lambda d: d.active)
        }

        return success_response({
            'salle_id': salle_id,
            'periode': {
                'date_debut': date_debut.isoformat(),
                'date_fin': date_fin.isoformat()
            },
            'horaires_ouverture': disponibilites,
            'creneaux_occupes': creneaux_occupes
        })

    @http.route('/api/v1/salles/<int:salle_id>/check-disponibilite', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @handle_exceptions
    def check_disponibilite(self, salle_id):
        """
        Vérifier la disponibilité d'une salle pour un créneau donné
        Body: { "date_debut": "...", "date_fin": "..." }
        """
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        date_debut_str = data.get('date_debut')
        date_fin_str = data.get('date_fin')

        if not date_debut_str or not date_fin_str:
            return error_response('date_debut et date_fin sont requis', 400)

        try:
            date_debut = datetime.fromisoformat(date_debut_str.replace('Z', '+00:00'))
            date_fin = datetime.fromisoformat(date_fin_str.replace('Z', '+00:00'))
        except ValueError:
            return error_response('Format de date invalide (ISO 8601)', 400)

        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée', 404)

        Reservation = request.env['rossignol.reservation'].sudo()
        disponible = Reservation.check_disponibilite(salle_id, date_debut, date_fin)

        # Vérifier les fermetures exceptionnelles
        if disponible:
            Fermeture = request.env['rossignol.fermeture'].sudo()
            fermetures = Fermeture.search([
                '|',
                ('salle_id', '=', salle_id),
                ('salle_id', '=', False),
                ('date_debut', '<', date_fin),
                ('date_fin', '>', date_debut),
                ('active', '=', True),
            ], limit=1)
            if fermetures:
                disponible = False

        # Calculer le montant
        duree = (date_fin - date_debut).total_seconds() / 3600
        montant = duree * salle.tarif_horaire

        return success_response({
            'disponible': disponible,
            'salle': {
                'id': salle.id,
                'name': salle.name,
                'tarif_horaire': salle.tarif_horaire
            },
            'creneau': {
                'date_debut': date_debut.isoformat(),
                'date_fin': date_fin.isoformat(),
                'duree_heures': duree,
                'montant_total': montant
            }
        })

    # Routes Admin
    @http.route('/api/v1/admin/salles', type='http', auth='none', methods=['POST'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def create_salle(self):
        """Créer une nouvelle salle (admin)"""
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        required_fields = ['name', 'capacite_min', 'capacite_max', 'tarif_horaire']
        missing_fields = [f for f in required_fields if f not in data]
        if missing_fields:
            return error_response(f'Champs requis manquants: {", ".join(missing_fields)}', 400)

        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.create({
            'name': data['name'],
            'capacite_min': data['capacite_min'],
            'capacite_max': data['capacite_max'],
            'tarif_horaire': data['tarif_horaire'],
            'description': data.get('description', ''),
            'active': data.get('active', True),
        })

        return success_response({'salle': salle.to_dict()}, status=201)

    @http.route('/api/v1/admin/salles/<int:salle_id>', type='http', auth='none', methods=['PUT'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def update_salle(self, salle_id):
        """Mettre à jour une salle (admin)"""
        try:
            data = json.loads(request.httprequest.data.decode('utf-8'))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error_response('Corps de requête JSON invalide', 400)

        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists():
            return error_response('Salle non trouvée', 404)

        update_vals = {}
        allowed_fields = ['name', 'capacite_min', 'capacite_max', 'tarif_horaire', 'description', 'active']
        for field in allowed_fields:
            if field in data:
                update_vals[field] = data[field]

        if update_vals:
            salle.write(update_vals)

        return success_response({'salle': salle.to_dict()})

    @http.route('/api/v1/admin/salles/<int:salle_id>', type='http', auth='none', methods=['DELETE'], csrf=False, cors='*')
    @jwt_required(token_type='admin')
    @handle_exceptions
    def delete_salle(self, salle_id):
        """Désactiver une salle (admin)"""
        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)

        if not salle.exists():
            return error_response('Salle non trouvée', 404)

        # Désactiver plutôt que supprimer
        salle.write({'active': False})

        return success_response(message='Salle désactivée avec succès')
