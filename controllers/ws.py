# -*- coding: utf-8 -*-
import base64
import hashlib
import hmac
import os
import time

from odoo import http
from odoo.http import request

from .main import success_response, error_response, handle_exceptions


class WebSocketController(http.Controller):
    """Jetons signés pour abonnement WebSocket sécurisé aux créneaux."""

    TOKEN_TTL_SECONDS = 300

    @classmethod
    def _secret(cls):
        return (
            os.environ.get('WS_SECRET_KEY')
            or os.environ.get('JWT_SECRET_KEY')
            or 'change-me-in-production'
        )

    @classmethod
    def _ws_public_url(cls):
        return os.environ.get('WS_PUBLIC_URL', 'ws://localhost:3001')

    @classmethod
    def issue_token(cls, salle_id):
        expires_at = int(time.time()) + cls.TOKEN_TTL_SECONDS
        payload = f'{int(salle_id)}:{expires_at}'
        signature = hmac.new(
            cls._secret().encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()
        raw = f'{payload}:{signature}'.encode('utf-8')
        token = base64.urlsafe_b64encode(raw).decode('utf-8').rstrip('=')
        return token, expires_at

    @classmethod
    def verify_token(cls, token, expected_salle_id):
        if not token:
            return False

        try:
            padded = token + '=' * (-len(token) % 4)
            decoded = base64.urlsafe_b64decode(padded.encode('utf-8')).decode('utf-8')
            payload, signature = decoded.rsplit(':', 1)
            salle_id_str, expires_at_str = payload.split(':', 1)
            salle_id = int(salle_id_str)
            expires_at = int(expires_at_str)
        except (ValueError, TypeError):
            return False

        if salle_id != int(expected_salle_id):
            return False
        if expires_at < int(time.time()):
            return False

        expected_sig = hmac.new(
            cls._secret().encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(signature, expected_sig)

    @http.route(
        '/api/v1/ws/subscribe-token',
        type='http',
        auth='none',
        methods=['GET'],
        csrf=False,
        cors='*',
    )
    @handle_exceptions
    def get_subscribe_token(self):
        """Émet un jeton court pour s'abonner au WebSocket d'une salle."""
        salle_id_param = request.params.get('salle_id')
        if not salle_id_param:
            return error_response('salle_id est requis', 400)

        try:
            salle_id = int(salle_id_param)
        except (TypeError, ValueError):
            return error_response('salle_id invalide', 400)

        Salle = request.env['rossignol.salle'].sudo()
        salle = Salle.browse(salle_id)
        if not salle.exists() or not salle.active:
            return error_response('Salle non trouvée', 404)

        token, expires_at = self.issue_token(salle_id)

        return success_response({
            'token': token,
            'salle_id': salle_id,
            'expires_at': expires_at,
            'ws_url': self._ws_public_url(),
        })