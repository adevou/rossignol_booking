# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError, UserError
from datetime import datetime, timedelta


class Reservation(models.Model):
    _name = 'rossignol.reservation'
    _description = 'Réservation'
    _order = 'date_debut desc'
    _rec_name = 'reference'

    STATES = [
        ('draft', 'Brouillon'),
        ('pending', 'En attente'),
        ('confirmed', 'Confirmée'),
        ('done', 'Terminée'),
        ('cancelled', 'Annulée'),
    ]

    reference = fields.Char(string='Référence', readonly=True, copy=False, default='Nouveau')

    salle_id = fields.Many2one('rossignol.salle', string='Salle', required=True)
    client_id = fields.Many2one('rossignol.client', string='Client', required=True)
    circonstance_id = fields.Many2one('rossignol.circonstance', string='Circonstance')

    date_debut = fields.Datetime(string='Date et heure de début', required=True)
    date_fin = fields.Datetime(string='Date et heure de fin', required=True)
    nb_personnes = fields.Integer(string='Nombre de personnes', required=True)

    demande_particuliere = fields.Text(string='Demande particulière')

    state = fields.Selection(STATES, string='État', default='draft')

    # Champs calculés
    duree = fields.Float(string='Durée (heures)', compute='_compute_duree', store=True)
    montant_total = fields.Float(string='Montant total (FCFA)', compute='_compute_montant', store=True)

    # Informations client (pour affichage rapide)
    client_nom = fields.Char(related='client_id.display_name', string='Nom du client', store=True)
    client_telephone = fields.Char(related='client_id.telephone', string='Téléphone')
    client_email = fields.Char(related='client_id.email', string='Email')

    # Dates de suivi
    date_creation = fields.Datetime(string='Date de création', default=fields.Datetime.now, readonly=True)
    date_confirmation = fields.Datetime(string='Date de confirmation', readonly=True)
    date_annulation = fields.Datetime(string='Date d\'annulation', readonly=True)
    motif_annulation = fields.Text(string='Motif d\'annulation')

    @api.model
    def create(self, vals):
        if vals.get('reference', 'Nouveau') == 'Nouveau':
            vals['reference'] = self.env['ir.sequence'].next_by_code('rossignol.reservation') or 'Nouveau'
        reservations = super().create(vals)
        for reservation in reservations:
            if reservation.state != 'cancelled':
                self.env['rossignol.creneaux.notifier'].notify_reservation(reservation, 'reserved')
        return reservations

    def write(self, vals):
        tracked = {}
        if 'state' in vals or 'date_debut' in vals or 'date_fin' in vals or 'salle_id' in vals:
            for reservation in self:
                tracked[reservation.id] = {
                    'salle_id': reservation.salle_id.id,
                    'date_debut': reservation.date_debut,
                    'date_fin': reservation.date_fin,
                    'state': reservation.state,
                }

        result = super().write(vals)

        if tracked:
            Notifier = self.env['rossignol.creneaux.notifier']
            for reservation in self:
                previous = tracked.get(reservation.id)
                if not previous:
                    continue

                if vals.get('state') == 'cancelled' or reservation.state == 'cancelled':
                    Notifier.notify_reservation(reservation, 'cancelled', previous=previous)
                elif reservation.state != 'cancelled':
                    action = 'confirmed' if vals.get('state') == 'confirmed' else 'updated'
                    Notifier.notify_reservation(reservation, action, previous=previous)

        return result

    @api.depends('date_debut', 'date_fin')
    def _compute_duree(self):
        for reservation in self:
            if reservation.date_debut and reservation.date_fin:
                delta = reservation.date_fin - reservation.date_debut
                reservation.duree = delta.total_seconds() / 3600
            else:
                reservation.duree = 0

    @api.depends('duree', 'salle_id.tarif_horaire')
    def _compute_montant(self):
        for reservation in self:
            reservation.montant_total = reservation.duree * reservation.salle_id.tarif_horaire

    @api.constrains('nb_personnes', 'salle_id')
    def _check_capacite(self):
        for reservation in self:
            if reservation.nb_personnes < reservation.salle_id.capacite_min:
                raise ValidationError(
                    f"Le nombre de personnes ({reservation.nb_personnes}) est inférieur "
                    f"à la capacité minimum de la salle ({reservation.salle_id.capacite_min})."
                )
            if reservation.nb_personnes > reservation.salle_id.capacite_max:
                raise ValidationError(
                    f"Le nombre de personnes ({reservation.nb_personnes}) dépasse "
                    f"la capacité maximum de la salle ({reservation.salle_id.capacite_max})."
                )

    @api.constrains('date_debut', 'date_fin')
    def _check_dates(self):
        for reservation in self:
            if reservation.date_fin <= reservation.date_debut:
                raise ValidationError("La date de fin doit être après la date de début.")

            # Vérifier durée minimum (1 heure)
            if reservation.duree < 1:
                raise ValidationError("La durée minimum de réservation est de 1 heure.")

            # Vérifier délai de réservation (24h à l'avance)
            now = fields.Datetime.now()
            if reservation.date_debut < now + timedelta(hours=24):
                if reservation.state in ('draft', 'pending'):
                    raise ValidationError("Les réservations doivent être faites au moins 24 heures à l'avance.")

    @api.constrains('date_debut', 'date_fin', 'salle_id')
    def _check_disponibilite(self):
        for reservation in self:
            if reservation.state == 'cancelled':
                continue

            # Vérifier les chevauchements
            domain = [
                ('id', '!=', reservation.id),
                ('salle_id', '=', reservation.salle_id.id),
                ('state', 'not in', ['cancelled']),
                '|',
                '&', ('date_debut', '<', reservation.date_fin), ('date_fin', '>', reservation.date_debut),
                '&', ('date_debut', '>=', reservation.date_debut), ('date_debut', '<', reservation.date_fin),
            ]
            conflits = self.search(domain)
            if conflits:
                raise ValidationError(
                    f"La salle {reservation.salle_id.name} n'est pas disponible pour ce créneau. "
                    f"Conflit avec la réservation {conflits[0].reference}."
                )

    def action_confirm(self):
        """Confirmer la réservation"""
        for reservation in self:
            if reservation.state not in ('draft', 'pending'):
                raise UserError("Seules les réservations en brouillon ou en attente peuvent être confirmées.")
            reservation.write({
                'state': 'confirmed',
                'date_confirmation': fields.Datetime.now()
            })
            self.env['rossignol.seed.messages'].notify_reservation_confirmed(reservation)
        return True

    def action_cancel(self):
        """Annuler la réservation"""
        for reservation in self:
            if reservation.state == 'done':
                raise UserError("Une réservation terminée ne peut pas être annulée.")
            reservation.write({
                'state': 'cancelled',
                'date_annulation': fields.Datetime.now()
            })
            self.env['rossignol.seed.messages'].notify_reservation_cancelled(reservation)
        return True

    def action_done(self):
        """Marquer la réservation comme terminée"""
        for reservation in self:
            if reservation.state != 'confirmed':
                raise UserError("Seules les réservations confirmées peuvent être marquées comme terminées.")
            reservation.write({'state': 'done'})
        return True

    def action_reset_draft(self):
        """Remettre en brouillon"""
        for reservation in self:
            if reservation.state == 'done':
                raise UserError("Une réservation terminée ne peut pas être remise en brouillon.")
            reservation.write({'state': 'draft'})
        return True

    def to_dict(self):
        """Convertir en dictionnaire pour l'API"""
        self.ensure_one()
        return {
            'id': self.id,
            'reference': self.reference,
            'salle': {
                'id': self.salle_id.id,
                'name': self.salle_id.name,
                'tarif_horaire': self.salle_id.tarif_horaire,
            },
            'client': self.client_id.to_dict() if self.client_id else None,
            'circonstance': {
                'id': self.circonstance_id.id,
                'name': self.circonstance_id.name,
            } if self.circonstance_id else None,
            'date_debut': self.date_debut.isoformat() if self.date_debut else None,
            'date_fin': self.date_fin.isoformat() if self.date_fin else None,
            'nb_personnes': self.nb_personnes,
            'duree': self.duree,
            'montant_total': self.montant_total,
            'demande_particuliere': self.demande_particuliere or '',
            'state': self.state,
            'state_label': dict(self.STATES).get(self.state, ''),
        }

    @api.model
    def check_disponibilite(self, salle_id, date_debut, date_fin):
        """Vérifier la disponibilité d'une salle"""
        domain = [
            ('salle_id', '=', salle_id),
            ('state', 'not in', ['cancelled']),
            '|',
            '&', ('date_debut', '<', date_fin), ('date_fin', '>', date_debut),
            '&', ('date_debut', '>=', date_debut), ('date_debut', '<', date_fin),
        ]
        conflits = self.search(domain)
        return len(conflits) == 0
