# -*- coding: utf-8 -*-
import json
import logging
import os
import socket
from datetime import datetime

_logger = logging.getLogger(__name__)

REDIS_CHANNEL = 'rossignol:creneaux'


class CreneauxNotifier:
    """Publie les changements de créneaux vers Redis pour le WebSocket temps réel."""

    @classmethod
    def _redis_send(cls, *args):
        host = os.environ.get('REDIS_HOST', 'redis')
        port = int(os.environ.get('REDIS_PORT', '6379'))
        password = os.environ.get('REDIS_PASSWORD', '')

        parts = []
        for arg in args:
            encoded = str(arg).encode('utf-8')
            parts.append(f'${len(encoded)}\r\n'.encode('utf-8') + encoded + b'\r\n')

        payload = f'*{len(args)}\r\n'.encode('utf-8') + b''.join(parts)

        sock = socket.create_connection((host, port), timeout=3)
        try:
            if password:
                cls._redis_send_raw(sock, 'AUTH', password)
                sock.recv(4096)

            sock.sendall(payload)
            sock.recv(4096)
        finally:
            sock.close()

    @classmethod
    def _redis_send_raw(cls, sock, *args):
        parts = []
        for arg in args:
            encoded = str(arg).encode('utf-8')
            parts.append(f'${len(encoded)}\r\n'.encode('utf-8') + encoded + b'\r\n')
        payload = f'*{len(args)}\r\n'.encode('utf-8') + b''.join(parts)
        sock.sendall(payload)

    @classmethod
    def publish(cls, salle_id, action, date_debut=None, date_fin=None):
        if not salle_id:
            return

        message = json.dumps({
            'event': 'creneaux_updated',
            'salle_id': int(salle_id),
            'action': action,
            'date_debut': date_debut.isoformat() if date_debut else None,
            'date_fin': date_fin.isoformat() if date_fin else None,
            'revision': datetime.utcnow().isoformat() + 'Z',
        }, ensure_ascii=False)

        try:
            cls._redis_send('PUBLISH', REDIS_CHANNEL, message)
        except Exception as exc:
            _logger.warning('Publication Redis créneaux échouée: %s', exc)

    @classmethod
    def from_reservation(cls, reservation, action):
        cls.publish(
            reservation.salle_id.id,
            action,
            reservation.date_debut,
            reservation.date_fin,
        )