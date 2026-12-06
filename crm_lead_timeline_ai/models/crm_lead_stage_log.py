from odoo import api, fields, models

SOURCES = [
    ("create", "Lead created"),
    ("manual", "Manual move"),
    ("ai_approved", "AI recommendation approved"),
    ("backfill", "Restored from chatter"),
]


class CrmLeadStageLog(models.Model):
    # one row per stay of a lead in a stage
    _name = "crm.lead.stage.log"
    _description = "Lead stage transition log"
    _order = "lead_id, date_in, id"
    _rec_name = "stage_id"

    lead_id = fields.Many2one(
        "crm.lead", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="lead_id.company_id", store=True)
    team_id = fields.Many2one(related="lead_id.team_id", store=True)
    lead_user_id = fields.Many2one(
        related="lead_id.user_id", store=True, string="Salesperson")
    from_stage_id = fields.Many2one("crm.stage", string="From stage")
    stage_id = fields.Many2one("crm.stage", string="Stage", required=True, index=True)
    stage_sequence = fields.Integer(related="stage_id.sequence", store=True)
    date_in = fields.Datetime(required=True, index=True)
    date_out = fields.Datetime(index=True)
    is_open = fields.Boolean(compute="_compute_is_open", store=True)
    duration_days = fields.Float(
        compute="_compute_duration", store=True, group_operator="avg")
    over_target = fields.Boolean(compute="_compute_duration", store=True)
    moved_by_id = fields.Many2one("res.users", string="Moved by")
    approved_by_id = fields.Many2one("res.users", string="AI move approved by")
    source = fields.Selection(SOURCES, required=True, default="manual")
    is_regression = fields.Boolean("Moved back")

    @api.depends("date_out")
    def _compute_is_open(self):
        for log in self:
            log.is_open = not log.date_out

    @api.depends("date_in", "date_out", "stage_id.x_target_days")
    def _compute_duration(self):
        now = fields.Datetime.now()
        for log in self:
            end = log.date_out or now
            log.duration_days = (
                round((end - log.date_in).total_seconds() / 86400.0, 2)
                if log.date_in else 0.0
            )
            target = log.stage_id.x_target_days
            log.over_target = bool(target) and log.duration_days > target

    @api.model
    def _cron_refresh_open_durations(self):
        logs = self.search([("is_open", "=", True)])
        self.env.add_to_compute(self._fields["duration_days"], logs)
        self.env.flush_all()
