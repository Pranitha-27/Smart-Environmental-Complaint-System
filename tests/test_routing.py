"""Unit tests for the routing module (DB rules + config fallback)."""
from app import db
from app.models import Department, RoutingRule
from app.services.routing import resolve_department


def _make_departments():
    mcc = Department(name="Municipal Corporation", email="mcc@demo.gov.in")
    pcb = Department(name="Pollution Control Board", email="pcb@demo.gov.in")
    db.session.add_all([mcc, pcb])
    db.session.commit()
    return mcc, pcb


def test_routing_rules_win(app):
    with app.app_context():
        mcc, pcb = _make_departments()
        db.session.add(RoutingRule(complaint_type="Waste Dumping", department_id=mcc.id))
        db.session.add(RoutingRule(complaint_type="Water Pollution", department_id=pcb.id))
        db.session.commit()

        assert resolve_department(db.session, "Waste Dumping").name == "Municipal Corporation"
        assert resolve_department(db.session, "Water Pollution").name == "Pollution Control Board"


def test_config_fallback_when_no_rules(app):
    """With departments present but no rules, config.DEFAULT_ROUTES is used."""
    with app.app_context():
        _make_departments()
        assert resolve_department(db.session, "Sewage Overflow").name == "Municipal Corporation"
        assert resolve_department(db.session, "Noise Pollution").name == "Pollution Control Board"
        assert resolve_department(db.session, "Air Pollution").name == "Pollution Control Board"


def test_unknown_type_returns_none(app):
    with app.app_context():
        _make_departments()
        assert resolve_department(db.session, "Alien Invasion") is None


def test_no_departments_returns_none(app):
    """Fresh DB without departments -> nothing to route to (no crash)."""
    with app.app_context():
        assert resolve_department(db.session, "Waste Dumping") is None
