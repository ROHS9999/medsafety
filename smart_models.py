"""Additive smart-update storage; no patient data is stored in the public product cache."""
from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey, inspect, text
from database import Base

class ProductCache(Base):
    __tablename__ = 'medicine_product_cache'
    query_key = Column(String, primary_key=True)
    evidence_json = Column(String, nullable=False)
    retrieved_at = Column(DateTime, nullable=False)

class ScheduleAcknowledgement(Base):
    __tablename__ = 'schedule_acknowledgements'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), index=True, nullable=False)
    medicine_id = Column(Integer, ForeignKey('medicines.id'), index=True, nullable=False)
    fingerprint = Column(String, nullable=False)
    valid_from = Column(Date, nullable=False)
    review_on = Column(Date, nullable=False)
    accepted_at = Column(DateTime, nullable=False)

def upgrade(engine):
    """Idempotent additive SQLite migration, after create_all; never rewrites medicine data."""
    if 'autofill_json' not in {c['name'] for c in inspect(engine).get_columns('medicines')}:
        with engine.begin() as connection:
            connection.execute(text('ALTER TABLE medicines ADD COLUMN autofill_json VARCHAR'))
