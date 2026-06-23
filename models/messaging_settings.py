# -*- coding: utf-8 -*-
from odoo import api, fields, models

PARAM_PREFIX = 'rossignol_booking.seed_messages_'


class RossignolMessagingSettings(models.TransientModel):
    _name = 'rossignol.messaging.settings'
    _description = 'Configuration SEED Messages'

    enabled = fields.Boolean(string='Activer les notifications', default=True)
    api_url = fields.Char(
        string='URL API SEED Messages',
        default='https://api-messages.seed.tg',
        required=True,
    )
    api_key = fields.Char(string='Clé API (X-API-Key)', help='Créée sur https://messages.seed.tg')
    sms_sender = fields.Char(
        string='Sender ID SMS',
        default='ROSSIGNOL',
        help='Sender ID approuvé sur SEED Messages',
    )
    email_from = fields.Char(
        string='Email expéditeur',
        help='Adresse vérifiée sur SEED Messages (from_email)',
    )
    admin_email = fields.Char(
        string='Email administrateur',
        help='Notifications de nouvelles réservations',
    )
    enable_sms = fields.Boolean(string='Envoyer les SMS', default=True)
    enable_email = fields.Boolean(string='Envoyer les emails', default=True)
    country = fields.Char(string='Pays SMS (ISO)', default='TG')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ICP = self.env['ir.config_parameter'].sudo()

        def get_bool(key, default='true'):
            return ICP.get_param(f'{PARAM_PREFIX}{key}', default).lower() in ('1', 'true', 'yes')

        res.update({
            'enabled': get_bool('enabled'),
            'api_url': ICP.get_param(f'{PARAM_PREFIX}api_url', 'https://api-messages.seed.tg'),
            'api_key': ICP.get_param(f'{PARAM_PREFIX}api_key', ''),
            'sms_sender': ICP.get_param(f'{PARAM_PREFIX}sms_sender', 'ROSSIGNOL'),
            'email_from': ICP.get_param(f'{PARAM_PREFIX}email_from', ''),
            'admin_email': ICP.get_param(f'{PARAM_PREFIX}admin_email', ''),
            'enable_sms': get_bool('enable_sms'),
            'enable_email': get_bool('enable_email'),
            'country': ICP.get_param(f'{PARAM_PREFIX}country', 'TG'),
        })
        return res

    def action_save(self):
        self.ensure_one()
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_param(f'{PARAM_PREFIX}enabled', str(self.enabled))
        ICP.set_param(f'{PARAM_PREFIX}api_url', (self.api_url or '').rstrip('/'))
        ICP.set_param(f'{PARAM_PREFIX}api_key', self.api_key or '')
        ICP.set_param(f'{PARAM_PREFIX}sms_sender', self.sms_sender or 'ROSSIGNOL')
        ICP.set_param(f'{PARAM_PREFIX}email_from', self.email_from or '')
        ICP.set_param(f'{PARAM_PREFIX}admin_email', self.admin_email or '')
        ICP.set_param(f'{PARAM_PREFIX}enable_sms', str(self.enable_sms))
        ICP.set_param(f'{PARAM_PREFIX}enable_email', str(self.enable_email))
        ICP.set_param(f'{PARAM_PREFIX}country', self.country or 'TG')
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Configuration enregistrée',
                'message': 'Les paramètres SEED Messages ont été mis à jour.',
                'type': 'success',
                'sticky': False,
            },
        }