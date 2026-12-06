from . import models


def post_init_hook(env):
    leads = env["crm.lead"].with_context(active_test=False).search([])
    leads._backfill_stage_logs()
