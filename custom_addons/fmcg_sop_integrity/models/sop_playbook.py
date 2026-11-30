from odoo import fields, models

from .sop_exception import RULE_SELECTION


class FmcgPlaybookArticle(models.Model):
    _name = 'fmcg.playbook.article'
    _description = 'S&OP Playbook Article'
    _inherit = ['mail.thread']
    _order = 'sequence, id'

    name = fields.Char(string="Title", required=True, tracking=True)
    category = fields.Selection([
        ('policy', "Policy"),
        ('sop', "SOP"),
        ('rule', "Rule explainer"),
        ('faq', "FAQ"),
    ], default='sop', required=True, index=True, tracking=True)
    rule = fields.Selection(RULE_SELECTION, string="Register Rule", index=True)
    body = fields.Html(string="Content")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
