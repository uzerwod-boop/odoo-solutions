"""Sends test stage suggestions to a local Odoo, like the agent would.

Only picks the next stage by sequence - the real agent decides based on the
lead's checklist and chatter.

    python3 ai_agent_demo.py
    python3 ai_agent_demo.py --lead 12
"""
import argparse
import os
import xmlrpc.client

URL = os.environ.get("ODOO_URL", "http://localhost:8069")
DB = os.environ.get("ODOO_DB", "test")
USER = os.environ.get("ODOO_USER", "admin")
PASSWORD = os.environ.get("ODOO_PASSWORD", "admin")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lead", type=int, help="lead id")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    uid = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/common").authenticate(DB, USER, PASSWORD, {})
    if not uid:
        raise SystemExit("Login failed: check ODOO_DB / ODOO_USER / ODOO_PASSWORD")
    models = xmlrpc.client.ServerProxy(f"{URL}/xmlrpc/2/object")

    def call(model, method, *a, **kw):
        return models.execute_kw(DB, uid, PASSWORD, model, method, list(a), kw)

    stages = call("crm.stage", "search_read", [], fields=["name", "sequence"], order="sequence, id")
    domain = [("id", "=", args.lead)] if args.lead else [
        ("type", "=", "opportunity"), ("x_ai_status", "!=", "pending")]
    leads = call("crm.lead", "search_read", domain,
                 fields=["name", "stage_id", "x_cycle_days", "x_kpi_status"], limit=args.limit)

    for lead in leads:
        ids = [s["id"] for s in stages]
        current = lead["stage_id"][0]
        pos = ids.index(current) if current in ids else -1
        if pos == -1 or pos + 1 >= len(ids):
            print(f"skip {lead['name']}: no next stage")
            continue
        nxt = stages[pos + 1]
        reason = (f"Checklist of stage '{lead['stage_id'][1]}' looks complete. "
                  f"Cycle so far: {lead['x_cycle_days']:.0f} days "
                  f"(KPI status: {lead['x_kpi_status']}). Suggest moving to '{nxt['name']}'.")
        call("crm.lead", "ai_submit_recommendation", [lead["id"]], nxt["id"], reason, confidence=0.8)
        print(f"{lead['name']}: suggested -> {nxt['name']}")


if __name__ == "__main__":
    main()
