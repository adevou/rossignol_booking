# -*- coding: utf-8 -*-
import hashlib
import hmac
import base64
import json
import time
import secrets
from odoo import models, fields, api
from odoo.exceptions import AccessDenied


class JWTToken(models.Model):
    _name = 'rossignol.jwt.token'
    _description = 'Token JWT'
    _order = 'create_date desc'

    token = fields.Char(string='Token', required=True, index=True)
    user_id = fields.Many2one('res.users', string='Utilisateur', ondelete='cascade')
    client_id = fields.Many2one('rossignol.client', string='Client', ondelete='cascade')
    token_type = fields.Selection([
        ('admin', 'Admin'),
        ('client', 'Client'),
    ], string='Type de token', required=True)
    expires_at = fields.Datetime(string='Expire le', required=True)
    is_revoked = fields.Boolean(string='Révoqué', default=False)
    last_used = fields.Datetime(string='Dernière utilisation')
    ip_address = fields.Char(string='Adresse IP')
    user_agent = fields.Char(string='User Agent')

    @api.model
    def get_secret_key(self):
        """Récupérer la clé secrète pour signer les tokens"""
        ICP = self.env['ir.config_parameter'].sudo()
        secret = ICP.get_param('rossignol_booking.jwt_secret')
        if not secret:
            secret = secrets.token_hex(32)
            ICP.set_param('rossignol_booking.jwt_secret', secret)
        return secret

    def _base64url_encode(self, data):
        """Encodage base64url sans padding"""
        if isinstance(data, str):
            data = data.encode('utf-8')
        return base64.urlsafe_b64encode(data).rstrip(b'=').decode('utf-8')

    def _base64url_decode(self, data):
        """Décodage base64url avec padding"""
        padding = 4 - len(data) % 4
        if padding != 4:
            data += '=' * padding
        return base64.urlsafe_b64decode(data)

    @api.model
    def generate_token(self, payload, expires_in=86400):
        """
        Générer un token JWT simple
        expires_in: durée de validité en secondes (défaut: 24h)
        """
        secret = self.get_secret_key()

        # Header
        header = {
            'alg': 'HS256',
            'typ': 'JWT'
        }

        # Payload avec expiration
        now = int(time.time())
        payload['iat'] = now
        payload['exp'] = now + expires_in
        payload['jti'] = secrets.token_hex(16)

        # Encodage
        header_b64 = self._base64url_encode(json.dumps(header))
        payload_b64 = self._base64url_encode(json.dumps(payload))

        # Signature
        message = f"{header_b64}.{payload_b64}"
        signature = hmac.new(
            secret.encode('utf-8'),
            message.encode('utf-8'),
            hashlib.sha256
        ).digest()
        signature_b64 = self._base64url_encode(signature)

        token = f"{header_b64}.{payload_b64}.{signature_b64}"
        return token, payload['exp']

    @api.model
    def verify_token(self, token):
        """
        Vérifier et décoder un token JWT
        Retourne le payload si valide, lève une exception sinon
        """
        if not token:
            raise AccessDenied("Token manquant")

        try:
            parts = token.split('.')
            if len(parts) != 3:
                raise AccessDenied("Format de token invalide")

            header_b64, payload_b64, signature_b64 = parts

            # Vérifier la signature
            secret = self.get_secret_key()
            message = f"{header_b64}.{payload_b64}"
            expected_signature = hmac.new(
                secret.encode('utf-8'),
                message.encode('utf-8'),
                hashlib.sha256
            ).digest()
            expected_signature_b64 = self._base64url_encode(expected_signature)

            if not hmac.compare_digest(signature_b64, expected_signature_b64):
                raise AccessDenied("Signature invalide")

            # Décoder le payload
            payload = json.loads(self._base64url_decode(payload_b64))

            # Vérifier l'expiration
            if payload.get('exp', 0) < time.time():
                raise AccessDenied("Token expiré")

            # Vérifier si le token est révoqué
            token_record = self.search([('token', '=', token), ('is_revoked', '=', False)], limit=1)
            if not token_record:
                raise AccessDenied("Token invalide ou révoqué")

            # Mettre à jour la dernière utilisation
            token_record.write({'last_used': fields.Datetime.now()})

            return payload

        except AccessDenied:
            raise
        except Exception as e:
            raise AccessDenied(f"Erreur de validation du token: {str(e)}")

    @api.model
    def create_admin_token(self, user, ip_address=None, user_agent=None):
        """Créer un token pour un administrateur"""
        payload = {
            'type': 'admin',
            'user_id': user.id,
            'login': user.login,
        }
        token, expires_at = self.generate_token(payload, expires_in=86400)  # 24h

        self.create({
            'token': token,
            'user_id': user.id,
            'token_type': 'admin',
            'expires_at': fields.Datetime.to_datetime(
                time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(expires_at))
            ),
            'ip_address': ip_address,
            'user_agent': user_agent,
        })

        return token

    @api.model
    def create_client_token(self, client, ip_address=None, user_agent=None):
        """Créer un token pour un client"""
        payload = {
            'type': 'client',
            'client_id': client.id,
            'email': client.email,
        }
        token, expires_at = self.generate_token(payload, expires_in=604800)  # 7 jours

        self.create({
            'token': token,
            'client_id': client.id,
            'token_type': 'client',
            'expires_at': fields.Datetime.to_datetime(
                time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(expires_at))
            ),
            'ip_address': ip_address,
            'user_agent': user_agent,
        })

        return token

    def revoke(self):
        """Révoquer un token"""
        self.write({'is_revoked': True})

    @api.model
    def cleanup_expired_tokens(self):
        """Nettoyer les tokens expirés (cron)"""
        expired = self.search([
            ('expires_at', '<', fields.Datetime.now())
        ])
        expired.unlink()
        return True

    @api.model
    def get_current_user(self, token):
        """Récupérer l'utilisateur ou client associé au token"""
        payload = self.verify_token(token)
        if payload.get('type') == 'admin':
            return self.env['res.users'].browse(payload.get('user_id'))
        elif payload.get('type') == 'client':
            return self.env['rossignol.client'].browse(payload.get('client_id'))
        return None
