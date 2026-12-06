from odoo import fields, models

MILESTONES = [
    ("qualified", "Qualified"),
    ("integration_start", "Integration start"),
    ("go_live", "Go-live on platform"),
]


class CrmStage(models.Model):
    _inherit = "crm.stage"

    x_milestone = fields.Selection(
        MILESTONES,
        string="Timeline milestone",
        help="Sets the matching date on the lead the first time it gets here.",
    )
    x_target_days = fields.Float("Target days in stage")
