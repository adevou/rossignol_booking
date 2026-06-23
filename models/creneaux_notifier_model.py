# -*- coding: utf-8 -*-
from odoo import models

from .creneaux_notifier import CreneauxNotifier


class CreneauxNotifierModel(models.AbstractModel):
    _name = 'rossignol.creneaux.notifier'
    _description = 'Notification temps réel des créneaux'

    def notify_reservation(self, reservation, action, previous=None):
        CreneauxNotifier.from_reservation(reservation, action)
        if previous and previous.get('salle_id') != reservation.salle_id.id:
            CreneauxNotifier.publish(
                previous['salle_id'],
                action,
                previous.get('date_debut'),
                previous.get('date_fin'),
            )