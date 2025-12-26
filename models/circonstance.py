# -*- coding: utf-8 -*-
from odoo import models, fields


class Circonstance(models.Model):
    _name = 'rossignol.circonstance'
    _description = 'Circonstance de réservation'
    _order = 'sequence, name'

    name = fields.Char(string='Nom', required=True)
    active = fields.Boolean(string='Active', default=True)
    sequence = fields.Integer(string='Séquence', default=10)
    description = fields.Text(string='Description')
    icon = fields.Char(string='Icône', help='Classe CSS de l\'icône')

    def to_dict(self):
        """Convertir en dictionnaire pour l'API"""
        self.ensure_one()
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'icon': self.icon or ''
        }
