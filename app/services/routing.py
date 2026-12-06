"""
Routing: send each complaint to the responsible department.

Order of preference:
  1. a RoutingRule row from the database (admin-editable at runtime), then
  2. the static DEFAULT_ROUTES map in config.py (fallback), else
  3. None (complaint stays "Unassigned" and staff route it manually).
"""
from config import Config


def resolve_department(session, complaint_type):
    """Return the Department for this complaint type (or None)."""
    from app.models import Department, RoutingRule

    # 1. admin-editable rules win
    rule = RoutingRule.query.filter_by(complaint_type=complaint_type).first()
    if rule and rule.department:
        return rule.department

    # 2. static fallback from config.py
    dept_name = Config.DEFAULT_ROUTES.get(complaint_type)
    if dept_name:
        return Department.query.filter_by(name=dept_name).first()

    # 3. nothing known
    return None


def routing_note(complaint_type):
    """Extra routing note (e.g. Noise -> also inform the Police)."""
    rule_note = ""
    try:
        from app.models import RoutingRule
        rule = RoutingRule.query.filter_by(complaint_type=complaint_type).first()
        rule_note = rule.note if rule else ""
    except Exception:
        rule_note = ""
    if complaint_type == "Noise Pollution":
        return rule_note or Config.NOISE_NOTE
    return rule_note
