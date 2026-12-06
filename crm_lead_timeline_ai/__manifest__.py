{
    "name": "CRM Lead Timeline & AI Approval",
    "version": "17.0.1.0.0",
    "summary": "Stage history, 45-day onboarding KPI and AI stage suggestions for CRM leads",
    "category": "Sales/CRM",
    "license": "LGPL-3",
    "depends": ["crm", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/crm_timeline_data.xml",
        "views/crm_stage_views.xml",
        "views/crm_lead_stage_log_views.xml",
        "views/crm_lead_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}
