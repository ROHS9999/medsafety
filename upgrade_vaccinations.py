"""Run once after updating models.py and vaccines.py. Adds the two new columns to the vaccinations table
(custom_name, custom_dose) and keeps every row. Safe to run more than once. Works on SQLite and PostgreSQL.
On Neon: set DATABASE_URL in your window first, then run it (same way as load_interactions.py in DEPLOY.md)."""
from sqlalchemy import inspect, text

from database import engine

NEW_COLUMNS = [
    ("vaccinations", "custom_name", "VARCHAR"),
    ("vaccinations", "custom_dose", "VARCHAR"),
]

with engine.begin() as connection:
    inspector = inspect(connection)
    for table, column, definition in NEW_COLUMNS:
        if column in [c["name"] for c in inspector.get_columns(table)]:
            print(f"{table}.{column}: already there")
        else:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
            print(f"{table}.{column}: added")
print("Done. Your data is kept.")
