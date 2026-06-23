# -*- coding: utf-8 -*-
{
    'name': 'Rossignol Booking',
    'version': '16.0.1.0.0',
    'category': 'SEDANA/Services',
    'summary': 'Système de réservation en ligne pour Rossignol Karaoke',
    'description': """
        Module de gestion des réservations pour Rossignol Karaoke
        =========================================================

        Fonctionnalités:
        - Gestion des salles de karaoké
        - Gestion des équipements
        - Réservations en ligne
        - API REST avec authentification JWT
        - Notifications automatiques
    """,
    'author': 'SEDANA',
    'website': 'https://sedana.tg',
    'license': 'LGPL-3',
    'depends': [
        'base',
    ],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/circonstance_data.xml',
        'data/equipement_type_data.xml',
        'data/salle_data.xml',
        'data/salle_images_data.xml',
        'views/reservation_views.xml',
        'views/salle_views.xml',
        'views/equipement_views.xml',
        'views/client_views.xml',
        'views/circonstance_views.xml',
        'views/disponibilite_views.xml',
        'views/messaging_settings_views.xml',
        'views/menu_views.xml',
    ],
    'assets': {
        'web.assets_backend': [],
    },
    'demo': [],
    'installable': True,
    'application': True,
    'auto_install': False,
}
