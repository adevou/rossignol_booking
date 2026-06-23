# -*- coding: utf-8 -*-
import json
import logging
import os
import urllib.error
import urllib.request
from odoo import api, models

_logger = logging.getLogger(__name__)

PARAM_PREFIX = 'rossignol_booking.seed_messages_'


class SeedMessages(models.AbstractModel):
    _name = 'rossignol.seed.messages'
    _description = 'Service SEED Messages (SMS + Email)'

    # -------------------------------------------------------------------------
    # Configuration
    # -------------------------------------------------------------------------

    @api.model
    def _config(self):
        ICP = self.env['ir.config_parameter'].sudo()

        def param(key, env_key=None, default=''):
            value = ICP.get_param(f'{PARAM_PREFIX}{key}')
            if value:
                return value
            if env_key:
                return os.environ.get(env_key, default)
            return default

        enabled = param('enabled', 'SEED_MESSAGES_ENABLED', 'false').lower() in ('1', 'true', 'yes')
        return {
            'enabled': enabled,
            'api_url': param('api_url', 'SEED_MESSAGES_API_URL', 'https://api-messages.seed.tg').rstrip('/'),
            'api_key': param('api_key', 'SEED_MESSAGES_API_KEY', ''),
            'sms_sender': param('sms_sender', 'SEED_MESSAGES_SMS_SENDER', 'ROSSIGNOL'),
            'email_from': param('email_from', 'SEED_MESSAGES_EMAIL_FROM', ''),
            'admin_email': param('admin_email', 'SEED_MESSAGES_ADMIN_EMAIL', ''),
            'enable_sms': param('enable_sms', 'SEED_MESSAGES_ENABLE_SMS', 'true').lower() in ('1', 'true', 'yes'),
            'enable_email': param('enable_email', 'SEED_MESSAGES_ENABLE_EMAIL', 'true').lower() in ('1', 'true', 'yes'),
            'country': param('country', 'SEED_MESSAGES_COUNTRY', 'TG'),
        }

    @api.model
    def _request(self, method, path, payload):
        config = self._config()
        if not config['enabled']:
            _logger.info('SEED Messages désactivé — notification ignorée')
            return None
        if not config['api_key']:
            _logger.warning('SEED Messages : clé API manquante')
            return None

        url = f"{config['api_url']}{path}"
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                'Content-Type': 'application/json',
                'X-API-Key': config['api_key'],
                'Accept': 'application/json',
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                body = response.read().decode('utf-8')
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode('utf-8', errors='replace')
            _logger.error('SEED Messages HTTP %s — %s', exc.code, error_body)
        except Exception as exc:
            _logger.exception('SEED Messages erreur réseau : %s', exc)
        return None

    # -------------------------------------------------------------------------
    # Envoi SMS / Email
    # -------------------------------------------------------------------------

    @api.model
    def send_sms(self, phone, text):
        config = self._config()
        if not config['enable_sms']:
            return None

        phone = self._normalize_phone(phone)
        if not phone:
            _logger.warning('SEED Messages SMS : numéro invalide')
            return None

        payload = {
            'to': phone,
            'sender': config['sms_sender'],
            'text': text,
            'country': config['country'],
        }
        return self._request('POST', '/v1/messages', payload)

    @api.model
    def send_email(self, to_email, subject, text, html=None):
        config = self._config()
        if not config['enable_email']:
            return None
        if not config['email_from']:
            _logger.warning('SEED Messages email : expéditeur (from_email) non configuré')
            return None
        if not to_email:
            return None

        payload = {
            'to': to_email,
            'from_email': config['email_from'],
            'subject': subject,
            'text': text,
        }
        if html:
            payload['html'] = html
        return self._request('POST', '/v1/emails', payload)

    @api.model
    def send_sms_and_email(self, phone, email, subject, text, html=None):
        """Envoie SMS et email via la même API SEED Messages."""
        results = {
            'sms': self.send_sms(phone, text) if phone else None,
            'email': self.send_email(email, subject, text, html=html) if email else None,
        }
        return results

    # -------------------------------------------------------------------------
    # Notifications réservation
    # -------------------------------------------------------------------------

    @api.model
    def notify_reservation_created(self, reservation):
        reservation.ensure_one()
        client = reservation.client_id
        date_str = self._format_datetime(reservation.date_debut)
        sms = (
            f"Rossignol Karaoke — Réservation {reservation.reference} enregistrée. "
            f"Salle {reservation.salle_id.name}, {date_str}. "
            f"Confirmation sous peu. +22870800707"
        )
        subject = f"Réservation {reservation.reference} — Rossignol Karaoke"
        text = self._reservation_email_body(reservation, 'enregistrée', 'pending')
        html = self._reservation_email_html(reservation, 'enregistrée', 'En attente de confirmation')

        self.send_sms_and_email(client.telephone, client.email, subject, sms, html=html)

        config = self._config()
        if config['admin_email']:
            admin_subject = f"[Nouvelle résa] {reservation.reference} — {reservation.salle_id.name}"
            admin_text = (
                f"Nouvelle réservation {reservation.reference}\n"
                f"Client : {client.display_name}\n"
                f"Tél : {client.telephone}\n"
                f"Salle : {reservation.salle_id.name}\n"
                f"Date : {date_str}\n"
                f"Personnes : {reservation.nb_personnes}\n"
                f"Montant : {int(reservation.montant_total):,} FCFA".replace(',', ' ')
            )
            self.send_email(config['admin_email'], admin_subject, admin_text)

    @api.model
    def notify_reservation_confirmed(self, reservation):
        reservation.ensure_one()
        client = reservation.client_id
        date_str = self._format_datetime(reservation.date_debut)
        sms = (
            f"Rossignol Karaoke — Réservation {reservation.reference} CONFIRMÉE. "
            f"Salle {reservation.salle_id.name}, {date_str}. "
            f"Montant : {int(reservation.montant_total)} FCFA. À bientôt !"
        )
        subject = f"Confirmation {reservation.reference} — Rossignol Karaoke"
        html = self._reservation_email_html(reservation, 'confirmée', 'Confirmée')
        self.send_sms_and_email(client.telephone, client.email, subject, sms, html=html)

    @api.model
    def notify_reservation_cancelled(self, reservation):
        reservation.ensure_one()
        client = reservation.client_id
        date_str = self._format_datetime(reservation.date_debut)
        sms = (
            f"Rossignol Karaoke — Réservation {reservation.reference} ANNULÉE. "
            f"Salle {reservation.salle_id.name}, {date_str}."
        )
        subject = f"Annulation {reservation.reference} — Rossignol Karaoke"
        html = self._reservation_email_html(reservation, 'annulée', 'Annulée')
        self.send_sms_and_email(client.telephone, client.email, subject, sms, html=html)

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------

    @api.model
    def _normalize_phone(self, phone):
        if not phone:
            return ''
        cleaned = phone.replace(' ', '').replace('-', '')
        if cleaned.startswith('00'):
            cleaned = '+' + cleaned[2:]
        if cleaned.startswith('0') and len(cleaned) >= 8:
            cleaned = '+228' + cleaned[1:]
        if not cleaned.startswith('+'):
            cleaned = '+228' + cleaned
        return cleaned

    @api.model
    def _format_datetime(self, dt):
        if not dt:
            return ''
        return dt.strftime('%d/%m/%Y à %H:%M')

    @api.model
    def _reservation_email_body(self, reservation, action_label, state_key):
        client = reservation.client_id
        return (
            f"Bonjour {client.prenoms},\n\n"
            f"Votre réservation {reservation.reference} est {action_label}.\n\n"
            f"Salle : {reservation.salle_id.name}\n"
            f"Date : {self._format_datetime(reservation.date_debut)}\n"
            f"Durée : {reservation.duree:.0f}h\n"
            f"Personnes : {reservation.nb_personnes}\n"
            f"Montant : {int(reservation.montant_total):,} FCFA\n\n"
            f"Rossignol Karaoke — Lomé\n"
            f"+228 70 80 07 07"
        ).replace(',', ' ')

    @api.model
    def _reservation_email_html(self, reservation, action_label, status_label):
        client = reservation.client_id
        montant = f"{int(reservation.montant_total):,}".replace(',', ' ')
        return f"""
        <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;color:#1a1a4e;">
          <h2 style="color:#1a1a4e;">Rossignol Karaoke</h2>
          <p>Bonjour <strong>{client.prenoms}</strong>,</p>
          <p>Votre réservation <strong>{reservation.reference}</strong> est <strong>{action_label}</strong>.</p>
          <table style="width:100%;border-collapse:collapse;margin:16px 0;">
            <tr><td style="padding:8px;border-bottom:1px solid #e2e8f0;">Statut</td>
                <td style="padding:8px;border-bottom:1px solid #e2e8f0;"><strong>{status_label}</strong></td></tr>
            <tr><td style="padding:8px;border-bottom:1px solid #e2e8f0;">Salle</td>
                <td style="padding:8px;border-bottom:1px solid #e2e8f0;">{reservation.salle_id.name}</td></tr>
            <tr><td style="padding:8px;border-bottom:1px solid #e2e8f0;">Date</td>
                <td style="padding:8px;border-bottom:1px solid #e2e8f0;">{self._format_datetime(reservation.date_debut)}</td></tr>
            <tr><td style="padding:8px;border-bottom:1px solid #e2e8f0;">Personnes</td>
                <td style="padding:8px;border-bottom:1px solid #e2e8f0;">{reservation.nb_personnes}</td></tr>
            <tr><td style="padding:8px;">Montant</td>
                <td style="padding:8px;"><strong>{montant} FCFA</strong></td></tr>
          </table>
          <p style="color:#64748b;font-size:14px;">Kégué, Lomé — +228 70 80 07 07</p>
        </div>
        """