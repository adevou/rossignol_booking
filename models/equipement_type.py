# -*- coding: utf-8 -*-
from odoo import models, fields


class EquipementType(models.Model):
    _name = 'rossignol.equipement.type'
    _description = 'Type d\'équipement'
    _order = 'name'

    name = fields.Char(string='Nom', required=True)
    icon = fields.Char(string='Icône', help='Classe CSS de l\'icône (ex: fa-microphone)')
    active = fields.Boolean(string='Actif', default=True)
