"""
Print every department's invite code from the current database.

Use this if /register/authority rejects a code: the app seeds TEST codes
(MCC-DEMO1 / PCB-DEMO1 / POL-DEMO1) only on a FIRST run with an empty
database. If this folder still has an app.db from an earlier version,
the departments already exist with their original codes - this script
shows what they really are:

    python scripts/show_codes.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run import app
from app.models import Department

with app.app_context():
    depts = Department.query.order_by(Department.name).all()
    if not depts:
        print("No departments yet - start the app once to seed them.")
    for d in depts:
        print(f"  {d.name:32s} invite code: {d.join_code or '(none)'}")
    print("\nRegister officers at  /register/authority  with the code that")
    print("belongs to their department (dashes and casing don't matter).")
