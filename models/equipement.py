# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class Equipement(models.Model):
    _name = 'rossignol.equipement'
    _description = 'Équipement de salle'
    _order = 'salle_id, type_id'

    salle_id = fields.Many2one('rossignol.salle', string='Salle', required=True, ondelete='cascade')
    type_id = fields.Many2one('rossignol.equipement.type', string='Type d\'équipement', required=True)
    quantite = fields.Integer(string='Quantité', required=True, default=1)

    name = fields.Char(string='Nom', compute='_compute_name', store=True)

    @api.depends('type_id', 'quantite')
    def _compute_name(self):
        for equip in self:
            if equip.type_id:
                equip.name = f"{equip.quantite}x {equip.type_id.name}"
            else:
                equip.name = ''

    @api.constrains('quantite')
    def _check_quantite(self):
        for equip in self:
            if equip.quantite < 1:
                raise ValidationError("La quantité doit être d'au moins 1.")

    _sql_constraints = [
        ('unique_salle_type', 'unique(salle_id, type_id)',
         'Chaque type d\'équipement ne peut être ajouté qu\'une seule fois par salle.')
    ]
