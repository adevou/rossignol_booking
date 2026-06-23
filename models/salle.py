# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class Salle(models.Model):
    _name = 'rossignol.salle'
    _description = 'Salle de Karaoké'
    _order = 'sequence, name'

    name = fields.Char(string='Nom de la salle', required=True)
    active = fields.Boolean(string='Active', default=True)
    sequence = fields.Integer(string='Séquence', default=10)

    capacite_min = fields.Integer(string='Capacité minimum', required=True, default=1)
    capacite_max = fields.Integer(string='Capacité maximum', required=True)
    tarif_horaire = fields.Float(string='Tarif horaire (FCFA)', required=True)

    description = fields.Html(string='Description')
    image_ids = fields.One2many('rossignol.salle.image', 'salle_id', string='Photos')
    image_principale = fields.Binary(string='Image principale', attachment=False)

    equipement_ids = fields.One2many('rossignol.equipement', 'salle_id', string='Équipements')
    disponibilite_ids = fields.One2many('rossignol.disponibilite', 'salle_id', string='Disponibilités')
    reservation_ids = fields.One2many('rossignol.reservation', 'salle_id', string='Réservations')

    # Champs calculés
    reservation_count = fields.Integer(string='Nombre de réservations', compute='_compute_reservation_count')
    equipement_summary = fields.Char(string='Résumé équipements', compute='_compute_equipement_summary')

    @api.depends('reservation_ids')
    def _compute_reservation_count(self):
        for salle in self:
            salle.reservation_count = len(salle.reservation_ids.filtered(lambda r: r.state != 'cancelled'))

    @api.depends('equipement_ids', 'equipement_ids.quantite', 'equipement_ids.type_id')
    def _compute_equipement_summary(self):
        for salle in self:
            summary = []
            for equip in salle.equipement_ids:
                summary.append(f"{equip.quantite} {equip.type_id.name}")
            salle.equipement_summary = ', '.join(summary) if summary else 'Aucun équipement'

    @api.constrains('capacite_min', 'capacite_max')
    def _check_capacite(self):
        for salle in self:
            if salle.capacite_min < 1:
                raise ValidationError("La capacité minimum doit être d'au moins 1 personne.")
            if salle.capacite_max < salle.capacite_min:
                raise ValidationError("La capacité maximum doit être supérieure ou égale à la capacité minimum.")

    @api.constrains('tarif_horaire')
    def _check_tarif(self):
        for salle in self:
            if salle.tarif_horaire <= 0:
                raise ValidationError("Le tarif horaire doit être supérieur à 0.")

    @api.model
    def _binary_to_base64(self, value):
        """Convertir un champ Binary Odoo en chaîne base64 pour l'API."""
        if not value:
            return None
        if isinstance(value, bytes):
            return value.decode('ascii')
        return value

    def to_dict(self, include_images=True):
        """Convertir en dictionnaire pour l'API"""
        self.ensure_one()
        data = {
            'id': self.id,
            'name': self.name,
            'capacite_min': self.capacite_min,
            'capacite_max': self.capacite_max,
            'tarif_horaire': self.tarif_horaire,
            'description': self.description or '',
            'equipements': [
                {
                    'type': eq.type_id.name,
                    'quantite': eq.quantite,
                    'icon': eq.type_id.icon or ''
                } for eq in self.equipement_ids
            ],
            'image_principale': self._binary_to_base64(self.image_principale),
            'image_mimetype': 'image/jpeg' if self.image_principale else None,
        }
        if include_images:
            data['images'] = [
                {
                    'id': img.id,
                    'image': self._binary_to_base64(img.image),
                    'mimetype': 'image/jpeg' if img.image else None,
                    'description': img.description or ''
                } for img in self.image_ids
            ]
        return data


class SalleImage(models.Model):
    _name = 'rossignol.salle.image'
    _description = 'Photo de salle'
    _order = 'sequence'

    salle_id = fields.Many2one('rossignol.salle', string='Salle', required=True, ondelete='cascade')
    image = fields.Binary(string='Image', required=True, attachment=False)
    description = fields.Char(string='Description')
    sequence = fields.Integer(string='Séquence', default=10)
