# crm_lead_timeline_ai

Odoo 17 module for the supplier onboarding pipeline in CRM.

Right now we can't tell how long a single lead actually takes to go live. The
only date we have is the planned start date, so every number is counted from
one shared date (01.06), not from when work on that lead started. This module
fixes that, and it also adds the "approve AI suggestion" button we talked about.

It hasn't been run on a real Odoo yet. Please install it on a test copy of the
database first, not on production.

## What it does

**Stage history.** Every time a lead changes stage, a row is saved: which stage,
when it came in, when it left, how many days, who moved it, and whether it went
backwards. You can see this on the lead (new "Timeline & KPI" tab) and in
CRM > Reporting > Stage history, which shows the average days per stage. That's
where the bottlenecks will show up.

**Old history is restored.** Odoo already logs stage changes in the chatter, so
when the module is installed it reads that log and rebuilds the history for
existing leads. We don't have to wait months to get data.

**Milestone dates.** On a stage you can mark it as Qualified, Integration start
or Go-live. When a lead reaches that stage for the first time, the date is
filled in on the lead.

**45-day KPI.** For each lead: cycle days (go-live minus integration start, or
qualification date, or creation date if nothing else is there), the deviation
from 45, and a status: live on time / live late / in progress / already late.
See CRM > Reporting > Onboarding KPI.

**Onboarding cost.** Hours spent on the lead times an hourly rate, plus direct
costs. This is the AC part of the profit formula.

**AI suggestions with approval.** The agent calls one method with the stage it
recommends and why. The lead gets a blue banner, the salesperson gets an
activity, and there are two buttons: Approve AI and Reject AI. Approve moves
the lead and records who approved it. Nothing moves without a person clicking.
If someone moves the lead by hand instead, the suggestion is marked as
superseded. We also store how long each suggestion waited for a decision.

There's also a bulk "Approve AI recommendations" action in the lead list, and
two filters: "Waiting for AI approval" and "Over 45-day KPI".

## Install

1. Copy the `crm_lead_timeline_ai` folder into the addons path.
2. Restart Odoo, turn on developer mode, Apps > Update Apps List.
3. Install "CRM Lead Timeline & AI Approval". The chatter history gets
   rebuilt during install.

## Setup

- CRM > Configuration > Stages: set the milestone on the qualification,
  integration start and go-live stages. Optionally set target days per stage.
- Settings > Technical > System Parameters:
  - `crm_lead_timeline_ai.kpi_days`, 45 by default
  - `crm_lead_timeline_ai.hourly_rate`, 0 by default, so put the real rate in
- Set the milestones before installing if you can. The milestone dates are
  filled in while the history is rebuilt, so stages marked later won't fill
  in dates for old leads.

Emails to suppliers on stage change don't need anything from this module. Use a
normal Automation Rule ("Stage is set to ..." > send email template).

## Connecting the agent

```python
models.execute_kw(db, uid, api_key, 'crm.lead', 'ai_submit_recommendation',
                  [[lead_id], stage_id, "why it should move"],
                  {'confidence': 0.8})
```

`ai_agent_demo.py` does this for a few leads so you can see how it works. It
just suggests the next stage in order. Connection settings come from env vars
`ODOO_URL`, `ODOO_DB`, `ODOO_USER`, `ODOO_PASSWORD`.

## Odoo 18

Three small changes:

- in the view files, `<tree>` becomes `<list>` and `tree` in `view_mode`
  becomes `list`
- remove the `numbercall` line from `data/crm_timeline_data.xml`
- `group_operator` still works but logs a warning, the new name is `aggregator`

## Odoo Online

If the database is on Odoo Online (the SaaS version), custom modules can't be
installed there at all. In that case the same thing has to be built with Studio
fields and Automation Rules that run code. Doable, just more manual work. On
premise or Odoo.sh is fine as is.

## Testing without a local Odoo

`docker-compose.yml` starts Odoo 17 with Postgres. If Docker doesn't run on
your machine, push this folder to a private GitHub repo and open it in
Codespaces (Code > Codespaces > Create codespace). The `.devcontainer` config
starts Odoo by itself and opens port 8069. Create a database with demo data,
install CRM, then this module.

## Not included yet

Revenue and variable costs per supplier after go-live (the CM part of the
formula). That data is in Sales and Accounting and is easier to join in the BI
layer. The stage history table works as the event log for that too.
