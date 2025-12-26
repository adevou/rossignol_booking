# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class Disponibilite(models.Model):
    _name = 'rossignol.disponibilite'
    _description = 'Disponibilité de salle'
    _order = 'salle_id, jour_semaine, heure_ouverture'

    JOURS_SEMAINE = [
        ('0', 'Lundi'),
        ('1', 'Mardi'),
        ('2', 'Mercredi'),
        ('3', 'Jeudi'),
        ('4', 'Vendredi'),
        ('5', 'Samedi'),
        ('6', 'Dimanche'),
    ]

    salle_id = fields.Many2one('rossignol.salle', string='Salle', required=True, ondelete='cascade')
    jour_semaine = fields.Selection(JOURS_SEMAINE, string='Jour de la semaine', required=True)
    heure_ouverture = fields.Float(string='Heure d\'ouverture', required=True)
    heure_fermeture = fields.Float(string='Heure de fermeture', required=True)
    active = fields.Boolean(string='Actif', default=True)

    name = fields.Char(string='Nom', compute='_compute_name', store=True)

    @api.depends('salle_id', 'jour_semaine', 'heure_ouverture', 'heure_fermeture')
    def _compute_name(self):
        for dispo in self:
            if dispo.salle_id and dispo.jour_semaine:
                jour_label = dict(self.JOURS_SEMAINE).get(dispo.jour_semaine, '')
                dispo.name = f"{dispo.salle_id.name} - {jour_label} ({dispo._format_heure(dispo.heure_ouverture)} - {dispo._format_heure(dispo.heure_fermeture)})"
            else:
                dispo.name = ''

    def _format_heure(self, heure):
        """Formater une heure float en HH:MM"""
        hours = int(heure)
        minutes = int((heure - hours) * 60)
        return f"{hours:02d}:{minutes:02d}"

    @api.constrains('heure_ouverture', 'heure_fermeture')
    def _check_heures(self):
        for dispo in self:
            if dispo.heure_ouverture < 0 or dispo.heure_ouverture >= 24:
                raise ValidationError("L'heure d'ouverture doit être entre 0 et 24.")
            if dispo.heure_fermeture < 0 or dispo.heure_fermeture >= 24:
                raise ValidationError("L'heure de fermeture doit être entre 0 et 24.")
            if dispo.heure_fermeture <= dispo.heure_ouverture:
                raise ValidationError("L'heure de fermeture doit être après l'heure d'ouverture.")

    _sql_constraints = [
        ('unique_salle_jour', 'unique(salle_id, jour_semaine)',
         'Une seule plage horaire par jour et par salle.')
    ]

    def to_dict(self):
        """Convertir en dictionnaire pour l'API"""
        self.ensure_one()
        return {
            'id': self.id,
            'jour_semaine': int(self.jour_semaine),
            'jour_label': dict(self.JOURS_SEMAINE).get(self.jour_semaine, ''),
            'heure_ouverture': self.heure_ouverture,
            'heure_fermeture': self.heure_fermeture,
            'heure_ouverture_str': self._format_heure(self.heure_ouverture),
            'heure_fermeture_str': self._format_heure(self.heure_fermeture),
        }


class FermetureExceptionnelle(models.Model):
    _name = 'rossignol.fermeture'
    _description = 'Fermeture exceptionnelle'
    _order = 'date_debut desc'

    name = fields.Char(string='Motif', required=True)
    salle_id = fields.Many2one('rossignol.salle', string='Salle',
                               help='Laisser vide pour fermeture générale')
    date_debut = fields.Datetime(string='Date de début', required=True)
    date_fin = fields.Datetime(string='Date de fin', required=True)
    active = fields.Boolean(string='Actif', default=True)

    @api.constrains('date_debut', 'date_fin')
    def _check_dates(self):
        for fermeture in self:
            if fermeture.date_fin <= fermeture.date_debut:
                raise ValidationError("La date de fin doit être après la date de début.")
