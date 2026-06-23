# -*- coding: utf-8 -*-
import json
import logging
import os
import socket
from datetime import datetime

from .creneaux_notifier import CreneauxNotifier

_logger = logging.getLogger(__name__)

HOLD_TTL_SECONDS = int(os.environ.get('CRENEAU_HOLD_TTL_SECONDS', '300'))


class RedisClient:
    """Client Redis minimal (RESP) pour les verrous de créneaux."""

    @classmethod
    def _connection(cls):
        host = os.environ.get('REDIS_HOST', 'redis')
        port = int(os.environ.get('REDIS_PORT', '6379'))
        password = os.environ.get('REDIS_PASSWORD', '')
        sock = socket.create_connection((host, port), timeout=3)
        if password:
            cls.execute_on_socket(sock, 'AUTH', password)
        return sock

    @classmethod
    def _encode_command(cls, *args):
        parts = []
        for arg in args:
            encoded = str(arg).encode('utf-8')
            parts.append(f'${len(encoded)}\r\n'.encode('utf-8') + encoded + b'\r\n')
        return f'*{len(args)}\r\n'.encode('utf-8') + b''.join(parts)

    @classmethod
    def _read_line(cls, sock):
        buffer = b''
        while not buffer.endswith(b'\r\n'):
            chunk = sock.recv(1)
            if not chunk:
                break
            buffer += chunk
        return buffer[:-2]

    @classmethod
    def _read_bulk(cls, sock, length):
        data = b''
        while len(data) < length + 2:
            data += sock.recv(length + 2 - len(data))
        return data[:length].decode('utf-8')

    @classmethod
    def _read_response(cls, sock):
        prefix = sock.recv(1)
        if not prefix:
            return None

        if prefix == b'+':
            return cls._read_line(sock).decode('utf-8')
        if prefix == b'-':
            raise RuntimeError(cls._read_line(sock).decode('utf-8'))
        if prefix == b':':
            return int(cls._read_line(sock))
        if prefix == b'$':
            length = int(cls._read_line(sock))
            if length < 0:
                return None
            return cls._read_bulk(sock, length)
        if prefix == b'*':
            count = int(cls._read_line(sock))
            return [cls._read_response(sock) for _ in range(count)]

        raise RuntimeError('Réponse Redis invalide')

    @classmethod
    def execute_on_socket(cls, sock, *args):
        sock.sendall(cls._encode_command(*args))
        return cls._read_response(sock)

    @classmethod
    def execute(cls, *args):
        sock = cls._connection()
        try:
            return cls.execute_on_socket(sock, *args)
        finally:
            sock.close()


class CreneauxHold:
    """Verrous temporaires Redis pour éviter les réservations concurrentes."""

    @classmethod
    def _hold_key(cls, salle_id, session_id):
        return f'rossignol:hold:{int(salle_id)}:{session_id}'

    @classmethod
    def _hold_pattern(cls, salle_id):
        return f'rossignol:hold:{int(salle_id)}:*'

    @classmethod
    def overlaps(cls, start_a, end_a, start_b, end_b):
        return start_a < end_b and end_a > start_b

    @classmethod
    def _parse_dt(cls, value):
        if isinstance(value, datetime):
            return value
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).replace(tzinfo=None)

    @classmethod
    def list_holds(cls, salle_id, exclude_session_id=None):
        holds = []
        try:
            keys = RedisClient.execute('KEYS', cls._hold_pattern(salle_id)) or []
        except Exception as exc:
            _logger.warning('Lecture holds Redis échouée: %s', exc)
            return holds

        for key in keys:
            try:
                raw = RedisClient.execute('GET', key)
                if not raw:
                    continue
                hold = json.loads(raw)
                if exclude_session_id and hold.get('session_id') == exclude_session_id:
                    continue
                holds.append(hold)
            except Exception:
                continue
        return holds

    @classmethod
    def _conflicts_with_holds(cls, salle_id, date_debut, date_fin, exclude_session_id=None):
        for hold in cls.list_holds(salle_id, exclude_session_id=exclude_session_id):
            hold_start = cls._parse_dt(hold['date_debut'])
            hold_end = cls._parse_dt(hold['date_fin'])
            if cls.overlaps(date_debut, date_fin, hold_start, hold_end):
                return True
        return False

    @classmethod
    def is_available(cls, env, salle_id, date_debut, date_fin, exclude_session_id=None):
        Reservation = env['rossignol.reservation'].sudo()
        if not Reservation.check_disponibilite(salle_id, date_debut, date_fin):
            return False
        return not cls._conflicts_with_holds(salle_id, date_debut, date_fin, exclude_session_id)

    @classmethod
    def acquire(cls, env, salle_id, session_id, date_debut, date_fin):
        if not session_id:
            return False, 'session_id requis'

        if not cls.is_available(env, salle_id, date_debut, date_fin, exclude_session_id=session_id):
            return False, 'Ce créneau vient d\'être pris par un autre utilisateur'

        payload = json.dumps({
            'salle_id': int(salle_id),
            'session_id': session_id,
            'date_debut': date_debut.isoformat(),
            'date_fin': date_fin.isoformat(),
            'created_at': datetime.utcnow().isoformat() + 'Z',
        }, ensure_ascii=False)

        try:
            RedisClient.execute(
                'SET',
                cls._hold_key(salle_id, session_id),
                payload,
                'EX',
                HOLD_TTL_SECONDS,
            )
        except Exception as exc:
            _logger.warning('Création hold Redis échouée: %s', exc)
            return False, 'Impossible de verrouiller le créneau'

        CreneauxNotifier.publish(salle_id, 'hold', date_debut, date_fin)
        return True, 'Créneau verrouillé temporairement'

    @classmethod
    def release(cls, salle_id, session_id):
        if not session_id:
            return
        try:
            RedisClient.execute('DEL', cls._hold_key(salle_id, session_id))
            CreneauxNotifier.publish(salle_id, 'hold_released')
        except Exception as exc:
            _logger.warning('Suppression hold Redis échouée: %s', exc)

    @classmethod
    def holds_as_creneaux(cls, salle_id, exclude_session_id=None):
        creneaux = []
        for hold in cls.list_holds(salle_id, exclude_session_id=exclude_session_id):
            creneaux.append({
                'date_debut': hold['date_debut'],
                'date_fin': hold['date_fin'],
                'type': 'hold',
                'session_id': hold.get('session_id'),
            })
        return creneaux