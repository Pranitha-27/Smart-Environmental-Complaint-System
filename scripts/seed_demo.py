"""
Optional: wipe and reseed the demo city.

The app ALREADY auto-seeds on the very first run (app/seed_data.py), so you
normally never need this script. Use it only to reset an existing database:

    python scripts/seed_demo.py --fresh
"""
import sys
from run import app
from app import db
from app.seed_data import seed_if_empty

if __name__ == "__main__":
    if "--fresh" not in sys.argv:
        print("This resets the database. Run:  python scripts/seed_demo.py --fresh")
        sys.exit(1)
    with app.app_context():
        db.drop_all()
        db.create_all()
    seed_if_empty(app)
    print("Fresh demo city created.")
