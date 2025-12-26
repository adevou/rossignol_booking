# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError
import re


class Client(models.Model):
    _name = 'rossignol.client'
    _description = 'Client'
    _order = 'prenoms, nom'
    _rec_name = 'display_name'

    nom = fields.Char(string='Nom')
    prenoms = fields.Char(string='Prénoms', required=True)
    email = fields.Char(string='Email', required=True)
    telephone = fields.Char(string='Téléphone', required=True)

    partner_id = fields.Many2one('res.partner', string='Contact Odoo', ondelete='set null')
    reservation_ids = fields.One2many('rossignol.reservation', 'client_id', string='Réservations')

    display_name = fields.Char(string='Nom complet', compute='_compute_display_name', store=True)
    reservation_count = fields.Integer(string='Nombre de réservations', compute='_compute_reservation_count')

    @api.depends('nom', 'prenoms')
    def _compute_display_name(self):
        for client in self:
            if client.nom:
                client.display_name = f"{client.prenoms} {client.nom}"
            else:
                client.display_name = client.prenoms

    @api.depends('reservation_ids')
    def _compute_reservation_count(self):
        for client in self:
            client.reservation_count = len(client.reservation_ids)

    @api.constrains('email')
    def _check_email(self):
        email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        for client in self:
            if client.email and not re.match(email_pattern, client.email):
                raise ValidationError("Format d'email invalide.")

    @api.constrains('telephone')
    def _check_telephone(self):
        phone_pattern = r'^\+?[0-9]{8,15}$'
        for client in self:
            phone = client.telephone.replace(' ', '').replace('-', '') if client.telephone else ''
            if phone and not re.match(phone_pattern, phone):
                raise ValidationError("Format de téléphone invalide. Utilisez le format +228XXXXXXXX.")

    @api.model
    def find_or_create(self, vals):
        """Trouver ou créer un client"""
        domain = [
            '|',
            ('email', '=ilike', vals.get('email')),
            ('telephone', '=', vals.get('telephone'))
        ]
        client = self.search(domain, limit=1)
        if client:
            # Mettre à jour les informations si nécessaire
            update_vals = {}
            if vals.get('nom') and not client.nom:
                update_vals['nom'] = vals['nom']
            if vals.get('prenoms') and vals['prenoms'] != client.prenoms:
                update_vals['prenoms'] = vals['prenoms']
            if update_vals:
                client.write(update_vals)
            return client
        return self.create(vals)

    def to_dict(self):
        """Convertir en dictionnaire pour l'API"""
        self.ensure_one()
        return {
            'id': self.id,
            'nom': self.nom or '',
            'prenoms': self.prenoms,
            'email': self.email,
            'telephone': self.telephone,
            'reservation_count': self.reservation_count
        }

    def _create_partner(self):
        """Créer un contact Odoo lié"""
        self.ensure_one()
        if not self.partner_id:
            partner = self.env['res.partner'].create({
                'name': self.display_name,
                'email': self.email,
                'phone': self.telephone,
            })
            self.partner_id = partner.id
        return self.partner_id
