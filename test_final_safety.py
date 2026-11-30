"""Narrow medical-data presentation fixes; synthetic amounts are not clinical limits."""
from datetime import timedelta

from history import build_summary
from safety import check_for_user
from test_daily_exposure import TODAY, add, env  # noqa: F401


def test_duplicate_aliases_are_detected_in_combined_safety(env):
    add(env,name='Synthetic alias A',salt_name='frusemide')
    add(env,name='Synthetic alias B',salt_name='furosemide')
    with env.Session() as db:report=check_for_user(db,1,today=TODAY)
    assert len(report.duplicates)==1
    assert set(report.duplicates[0].medicines)=={'Synthetic alias A','Synthetic alias B'}


def test_summary_does_not_call_future_course_current(env):
    add(env,name='Synthetic Future',start_date=TODAY+timedelta(days=3),end_date=TODAY+timedelta(days=7))
    with env.Session() as db:report=build_summary(db,1,today=TODAY)
    sections={section.title:section.lines for section in report.sections}
    assert sections['Medicines now']==['None.']
    assert 'Synthetic Future' in sections['Medicines not started'][0]


def test_missing_end_date_is_not_invented_long_term_treatment(env):
    add(env,name='Synthetic unknown end',end_date=None,duration_days=None)
    with env.Session() as db:report=build_summary(db,1,today=TODAY)
    current=next(section for section in report.sections if section.title=='Medicines now')
    assert 'end date not recorded' in current.lines[0] and 'long-term' not in current.lines[0]
