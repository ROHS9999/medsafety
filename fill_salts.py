"""Brand table helpers (Brick 29). Run from the project folder:
    python fill_salts.py          fills EMPTY salts of medicines already saved (only sure matches; never changes a salt)
    python fill_salts.py check    lists brand-table salts that are missing from the interaction data
Safe to run again."""
import sys

from sqlalchemy import or_

import models
import product_lookup
from brands import default_brands, matcher_for
from database import SessionLocal
from safety import known_names, resolve, split_salts


def fill(db) -> dict:
    matcher = matcher_for(db)
    filled, left = 0, set()
    empty = db.query(models.Medicine).filter(or_(models.Medicine.salt_name.is_(None), models.Medicine.salt_name == ""))
    for medicine in empty:
        evidence = product_lookup.lookup(db, medicine.name, external=False)
        salt, source = product_lookup.ingredient_identity(evidence)
        # Even explicit maintenance must not apply new product facts over conflicting saved strengths.
        if product_lookup.saved_conflicts(medicine, evidence):
            left.add(medicine.name)
            continue
        if salt:
            medicine.salt_name = salt
            medicine.salt_source = source
            filled += 1
        else:
            left.add(medicine.name)
    db.commit()
    return {"filled": filled, "no_match": sorted(left)}


def check(db) -> list:
    """Brand rows whose salt is not in the interaction data. Such a medicine cannot be checked for interactions."""
    known = known_names(db)
    table = default_brands()
    problems = []
    for key, salt in table.salts.items():
        missing = [part for part in split_salts(salt) if resolve(part, known) is None]
        if missing:
            problems.append((table.brands[key], salt, missing))
    return problems


if __name__ == "__main__":
    with SessionLocal() as session:
        if len(sys.argv) > 1 and sys.argv[1] == "check":
            rows = check(session)
            print(f"{len(rows)} brand row(s) have a salt that is not in the interaction data:")
            for brand, salt, missing in rows:
                print(f"  {brand}: {salt}  (not found: {', '.join(missing)})")
        else:
            result = fill(session)
            print(f"Filled {result['filled']} empty salt(s).")
            if result["no_match"]:
                print("No match for these names (add them to knowledge/brand_salts.csv):")
                for name in result["no_match"]:
                    print("  " + name)
