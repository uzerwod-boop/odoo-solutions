import logging
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

PARAM_KPI_DAYS = "crm_lead_timeline_ai.kpi_days"
PARAM_HOURLY_RATE = "crm_lead_timeline_ai.hourly_rate"
AI_ACTIVITY_XMLID = "crm_lead_timeline_ai.mail_activity_type_ai_review"

MILESTONE_FIELDS = {
    "qualified": "x_date_qualified",
    "integration_start": "x_date_integration_start",
    "go_live": "x_date_go_live",
}


class CrmLead(models.Model):
    _inherit = "crm.lead"

    # timeline
    x_stage_log_ids = fields.One2many(
        "crm.lead.stage.log", "lead_id", string="Stage history")
    x_date_qualified = fields.Datetime("Qualified on", tracking=True)
    x_date_integration_start = fields.Datetime("Integration started on", tracking=True)
    x_date_go_live = fields.Datetime(
        "Go-live (actual)", tracking=True,
        help="Real go-live date, not the planned one.")
    x_cycle_start = fields.Datetime(
        "Cycle start", compute="_compute_cycle", store=True,
        help="Integration start, or qualification, or creation date.")
    x_cycle_start_basis = fields.Selection(
        [("integration_start", "Integration start"),
         ("qualified", "Qualification"),
         ("create", "Lead creation")],
        compute="_compute_cycle", store=True)
    x_cycle_days = fields.Float(
        "Cycle days", compute="_compute_cycle", store=True, group_operator="avg")
    x_kpi_days = fields.Float("KPI norm (days)", compute="_compute_cycle", store=True)
    x_kpi_deviation = fields.Float(
        "Deviation from KPI (days)", compute="_compute_cycle", store=True,
        group_operator="avg")
    x_kpi_status = fields.Selection(
        [("met", "Live within KPI"),
         ("missed", "Live, KPI missed"),
         ("on_track", "In progress, on track"),
         ("overdue", "In progress, already over KPI")],
        compute="_compute_cycle", store=True, string="KPI status")
    x_stage_moves = fields.Integer(
        "Stage moves", compute="_compute_stage_stats", store=True)
    x_regressions = fields.Integer(
        "Moves back", compute="_compute_stage_stats", store=True)

    # onboarding cost (AC)
    x_onboarding_hours = fields.Float("Onboarding hours", tracking=True)
    x_direct_cost = fields.Monetary(
        "Direct onboarding cost", currency_field="company_currency", tracking=True)
    x_acquisition_cost = fields.Monetary(
        "Acquisition & integration cost (AC)", currency_field="company_currency",
        compute="_compute_acquisition_cost", store=True,
        help="hours * hourly rate + direct cost")

    # AI suggestions - a person has to approve them
    x_ai_status = fields.Selection(
        [("none", "No recommendation"),
         ("pending", "Waiting for approval"),
         ("approved", "Approved"),
         ("rejected", "Rejected"),
         ("superseded", "Superseded by manual move")],
        default="none", required=True, tracking=True, string="AI status")
    x_ai_next_stage_id = fields.Many2one("crm.stage", "AI: recommended stage")
    x_ai_reason = fields.Text("AI: reasoning")
    x_ai_confidence = fields.Float("AI: confidence")
    x_ai_suggested_at = fields.Datetime("AI: suggested on")
    x_ai_decided_by = fields.Many2one("res.users", "AI: decided by")
    x_ai_decided_at = fields.Datetime("AI: decided on")
    x_ai_wait_hours = fields.Float(
        "AI: hours waiting for approval")

    def _kpi_days(self):
        return float(self.env["ir.config_parameter"].sudo().get_param(PARAM_KPI_DAYS, 45))

    @api.depends("x_date_go_live", "x_date_integration_start",
                 "x_date_qualified", "create_date")
    def _compute_cycle(self):
        kpi = self._kpi_days()
        now = fields.Datetime.now()
        for lead in self:
            if lead.x_date_integration_start:
                start, basis = lead.x_date_integration_start, "integration_start"
            elif lead.x_date_qualified:
                start, basis = lead.x_date_qualified, "qualified"
            else:
                start, basis = lead.create_date, "create"
            lead.x_cycle_start = start
            lead.x_cycle_start_basis = basis if start else False
            lead.x_kpi_days = kpi
            if not start:
                lead.x_cycle_days = lead.x_kpi_deviation = 0.0
                lead.x_kpi_status = False
                continue
            end = lead.x_date_go_live or now
            days = round((end - start).total_seconds() / 86400.0, 2)
            lead.x_cycle_days = days
            lead.x_kpi_deviation = round(days - kpi, 2)
            if lead.x_date_go_live:
                lead.x_kpi_status = "met" if days <= kpi else "missed"
            else:
                lead.x_kpi_status = "on_track" if days <= kpi else "overdue"

    @api.depends("x_stage_log_ids", "x_stage_log_ids.is_regression")
    def _compute_stage_stats(self):
        for lead in self:
            logs = lead.x_stage_log_ids
            lead.x_stage_moves = len(logs.filtered("from_stage_id"))
            lead.x_regressions = len(logs.filtered("is_regression"))

    @api.depends("x_onboarding_hours", "x_direct_cost")
    def _compute_acquisition_cost(self):
        rate = float(self.env["ir.config_parameter"].sudo().get_param(PARAM_HOURLY_RATE, 0))
        for lead in self:
            lead.x_acquisition_cost = lead.x_onboarding_hours * rate + lead.x_direct_cost

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        Log = self.env["crm.lead.stage.log"].sudo()
        for lead in leads.filtered("stage_id"):
            Log.create({
                "lead_id": lead.id,
                "stage_id": lead.stage_id.id,
                "date_in": lead.create_date,
                "moved_by_id": self.env.uid,
                "source": "create",
            })
            lead._set_milestone_dates(lead.stage_id, lead.create_date)
        return leads

    def write(self, vals):
        if "stage_id" not in vals or self.env.context.get("timeline_skip_log"):
            return super().write(vals)

        old_stage = {lead.id: lead.stage_id for lead in self}
        res = super().write(vals)

        now = fields.Datetime.now()
        source = self.env.context.get("timeline_source", "manual")
        approver = self.env.context.get("timeline_approver_id")
        Log = self.env["crm.lead.stage.log"].sudo()
        for lead in self:
            prev = old_stage[lead.id]
            new = lead.stage_id
            if prev == new:
                continue
            Log.search([("lead_id", "=", lead.id), ("is_open", "=", True)]).write(
                {"date_out": now})
            Log.create({
                "lead_id": lead.id,
                "from_stage_id": prev.id,
                "stage_id": new.id,
                "date_in": now,
                "moved_by_id": self.env.uid,
                "approved_by_id": approver,
                "source": source,
                "is_regression": bool(prev) and new.sequence < prev.sequence,
            })
            lead._set_milestone_dates(new, now)
            if source == "manual" and lead.x_ai_status == "pending":
                lead._close_ai_activity(_("Lead moved manually"))
                lead.with_context(timeline_skip_log=True).write(
                    {"x_ai_status": "superseded"})
        return res

    def _set_milestone_dates(self, stage, when):
        field = MILESTONE_FIELDS.get(stage.x_milestone)
        if field and not self[field]:
            self.with_context(timeline_skip_log=True).write({field: when})

    def _backfill_stage_logs(self):
        # stage_id is tracked in the chatter by default, so moves made before
        # the module was installed can be rebuilt from mail_tracking_value
        Log = self.env["crm.lead.stage.log"].sudo()
        leads = self.filtered(lambda l: not l.x_stage_log_ids)
        if not leads:
            return 0
        stage_field = self.env["ir.model.fields"]._get("crm.lead", "stage_id")
        self.env.cr.execute("""
            SELECT m.res_id, m.date, t.old_value_integer, t.new_value_integer,
                   u.id
              FROM mail_tracking_value t
              JOIN mail_message m ON m.id = t.mail_message_id
         LEFT JOIN res_users u ON u.partner_id = m.author_id
             WHERE m.model = 'crm.lead'
               AND m.res_id IN %s
               AND t.field_id = %s
          ORDER BY m.res_id, m.date, t.id
        """, (tuple(leads.ids), stage_field.id))
        moves = defaultdict(list)
        for res_id, date, old_id, new_id, user_id in self.env.cr.fetchall():
            moves[res_id].append((date, old_id, new_id, user_id))

        Stage = self.env["crm.stage"].with_context(active_test=False)
        created = 0
        for lead in leads:
            history = moves.get(lead.id, [])
            first_stage = history[0][1] if history else lead.stage_id.id
            if not first_stage:
                continue
            rows = [{
                "lead_id": lead.id,
                "stage_id": first_stage,
                "date_in": lead.create_date,
                "source": "backfill",
            }]
            for date, old_id, new_id, user_id in history:
                if not new_id:
                    continue
                rows[-1]["date_out"] = date
                old_stage, new_stage = Stage.browse(old_id), Stage.browse(new_id)
                rows.append({
                    "lead_id": lead.id,
                    "from_stage_id": old_id or False,
                    "stage_id": new_id,
                    "date_in": date,
                    "moved_by_id": user_id,
                    "source": "backfill",
                    "is_regression": bool(old_id) and new_stage.sequence < old_stage.sequence,
                })
            logs = Log.create(rows)
            created += len(logs)
            for log in logs:
                lead._set_milestone_dates(log.stage_id, log.date_in)
        _logger.info("backfilled %s stage log rows for %s leads", created, len(leads))
        return created

    def action_backfill_stage_logs(self):
        count = self._backfill_stage_logs()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Stage history"),
                "message": _("%s history rows restored from chatter.", count),
                "type": "success",
            },
        }

    def ai_submit_recommendation(self, stage_id, reason, confidence=None):
        # called by the agent over RPC, see ai_agent_demo.py
        stage = self.env["crm.stage"].browse(stage_id).exists()
        if not stage:
            raise UserError(_("Unknown stage id %s", stage_id))
        now = fields.Datetime.now()
        for lead in self:
            if lead.x_ai_status == "pending":
                lead._close_ai_activity(_("Replaced by a newer AI recommendation"))
            lead.with_context(timeline_skip_log=True).write({
                "x_ai_status": "pending",
                "x_ai_next_stage_id": stage.id,
                "x_ai_reason": reason,
                "x_ai_confidence": confidence or 0.0,
                "x_ai_suggested_at": now,
                "x_ai_decided_by": False,
                "x_ai_decided_at": False,
                "x_ai_wait_hours": 0.0,
            })
            lead.activity_schedule(
                AI_ACTIVITY_XMLID,
                summary=_("AI suggests: %s", stage.name),
                note=reason,
                user_id=(lead.user_id or self.env.user).id,
            )
        return True

    def _check_ai_pending(self):
        not_pending = self.filtered(lambda l: l.x_ai_status != "pending")
        if not_pending:
            raise UserError(_("No AI recommendation waiting for approval on: %s",
                              ", ".join(not_pending.mapped("name"))))

    def _ai_decision_vals(self, status):
        now = fields.Datetime.now()
        wait = (now - self.x_ai_suggested_at).total_seconds() / 3600.0 \
            if self.x_ai_suggested_at else 0.0
        return {
            "x_ai_status": status,
            "x_ai_decided_by": self.env.uid,
            "x_ai_decided_at": now,
            "x_ai_wait_hours": round(wait, 2),
        }

    def action_ai_approve(self):
        self._check_ai_pending()
        for lead in self:
            target = lead.x_ai_next_stage_id
            lead._close_ai_activity(_("Approved"))
            lead.with_context(timeline_skip_log=True).write(
                lead._ai_decision_vals("approved"))
            lead.with_context(
                timeline_source="ai_approved",
                timeline_approver_id=self.env.uid,
            ).write({"stage_id": target.id})
            lead.message_post(body=_("AI recommendation approved: moved to %s.", target.name))
        return True

    def action_ai_reject(self):
        self._check_ai_pending()
        for lead in self:
            lead._close_ai_activity(_("Rejected"))
            lead.with_context(timeline_skip_log=True).write(
                lead._ai_decision_vals("rejected"))
            lead.message_post(body=_("AI recommendation to move to %s was rejected.",
                                     lead.x_ai_next_stage_id.name))
        return True

    def _close_ai_activity(self, feedback):
        activity_type = self.env.ref(AI_ACTIVITY_XMLID, raise_if_not_found=False)
        if not activity_type:
            return
        self.activity_ids.filtered(
            lambda a: a.activity_type_id == activity_type
        ).action_feedback(feedback=feedback)

    @api.model
    def _cron_refresh_timeline(self):
        # leads that are not live yet keep ageing, recompute once a day
        open_leads = self.search([("x_date_go_live", "=", False), ("active", "=", True)])
        for fname in ("x_cycle_days", "x_acquisition_cost"):
            self.env.add_to_compute(self._fields[fname], open_leads)
        self.env["crm.lead.stage.log"]._cron_refresh_open_durations()
        self.env.flush_all()
