"""Part 5: medicine dose reminders (Taken / Pending / Missed), chosen times, and vaccine reminders.
Synthetic patients only. Uses the same fixtures as test_reminders.py."""
from datetime import date, timedelta

import models
from test_reminders import TODAY, add_medicine, days_ago, days_ahead, env, login, profile  # noqa: F401  (env is a fixture)


def doses(client, h, at="12:00", days_back=0, on=None):
    r = client.get(f"/doses?at={at}&days_back={days_back}" + (f"&on_date={on}" if on else ""), headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def today_doses(client, h, at="12:00"):
    return doses(client, h, at)["days"][0]["doses"]


def take(client, h, med_id, slot, day=None):
    return client.post("/doses/take", headers=h, json={"medicine_id": med_id, "scheduled_date": str(day or TODAY), "slot": slot})


def undo(client, h, med_id, slot, day=None):
    return client.post("/doses/undo", headers=h, json={"medicine_id": med_id, "scheduled_date": str(day or TODAY), "slot": slot})


def backdate(env, med_id, days):
    """Pretend MedSafety has been tracking this medicine for `days` days (a new medicine is tracked from its first complete day)."""
    with env.Session() as db:
        db.add(models.DoseTracking(user_id=1, medicine_id=med_id, tracked_from=TODAY - timedelta(days=days)))
        db.commit()


def by(doses_list):
    return {(d["name"], d["slot"]): d for d in doses_list}


# ---------------------------------------------------------------- 1. a complete, confirmed schedule

def test_complete_schedule_gives_doses_with_the_saved_dose_and_times(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00 and 20:00", duration_days=30, start_date=days_ago(1))
    report = doses(env.client, h, at="07:00")
    day = report["days"][0]
    assert day["date"] == str(TODAY)
    assert [(d["label"], d["status"], d["dose"]) for d in day["doses"]] == [("08:00", "pending", "500 mg"), ("20:00", "pending", "500 mg")]
    assert (day["taken"], day["pending"], day["missed"]) == (0, 2, 0)
    assert all(d["time"] and not d["times_chosen_by_user"] for d in day["doses"])
    assert "doctor" in report["disclaimer"].lower()


def test_time_of_day_has_no_clock_time_and_is_never_missed_today(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Ecosprin 75", dose="75 mg", frequency="morning and night", duration_days=30, start_date=days_ago(1))
    d = today_doses(env.client, h, at="23:59")
    assert [(x["label"], x["time"], x["status"]) for x in d] == [("Morning", None, "pending"), ("Night", None, "pending")]


# ---------------------------------------------------------------- 2. missing details: nothing is invented

def test_missing_frequency_gives_no_doses_and_asks_for_confirmation(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Mystery", dose="5 mg", frequency=None, duration_days=10, start_date=days_ago(1))
    add_medicine(env.client, h, name="Unclear", dose="5 mg", frequency="as directed", duration_days=10, start_date=days_ago(1))
    add_medicine(env.client, h, name="No dose", dose=None, frequency="08:00", duration_days=10, start_date=days_ago(1))
    report = doses(env.client, h)
    assert report["days"][0]["doses"] == []
    items = {i["name"]: i for i in report["plan_items"]}
    assert all(i["schedule_status"] == "needs_confirmation" for i in items.values())
    assert any("frequency is missing" in x for x in items["Mystery"]["schedule_issues"])
    assert "Dose is not specified." in items["No dose"]["schedule_issues"]
    assert "Schedule needs confirmation" in items["Mystery"]["note"]


def test_a_count_without_a_time_is_not_turned_into_times(env):
    h = login(env.client)
    for name, freq in (("A", "OD"), ("B", "BD"), ("C", "TDS"), ("D", "1-0-1")):
        add_medicine(env.client, h, name=name, dose="1 tab", frequency=freq, duration_days=10, start_date=days_ago(1))
    report = doses(env.client, h)
    assert report["days"][0]["doses"] == []
    items = {i["name"]: i for i in report["plan_items"]}
    assert {n: i["times_per_day_needed"] for n, i in items.items()} == {"A": 1, "B": 2, "C": 3, "D": 2}
    assert all("timing needs confirmation" in " ".join(i["schedule_issues"]) for i in items.values())


def test_as_needed_medicine_has_no_fixed_doses(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Cough syrup", dose="10 ml", frequency="SOS", duration_days=10, start_date=days_ago(1))
    report = doses(env.client, h)
    assert report["days"][0]["doses"] == []
    assert report["plan_items"][0]["schedule_status"] == "as_needed"


# ---------------------------------------------------------------- 3. several medicines, different times

def test_several_medicines_are_listed_in_time_order(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Later", dose="1 tab", frequency="20:30", duration_days=10, start_date=days_ago(1))
    add_medicine(env.client, h, name="Early", dose="2 tabs", frequency="07:15", duration_days=10, start_date=days_ago(1))
    add_medicine(env.client, h, name="Both", dose="3 ml", frequency="07:15 and 13:00", duration_days=10, start_date=days_ago(1))
    add_medicine(env.client, h, name="Bedtime", dose="1 tab", frequency="HS", duration_days=10, start_date=days_ago(1))
    got = [(d["label"], d["name"], d["dose"]) for d in today_doses(env.client, h, at="06:00")]
    assert got == [("07:15", "Both", "3 ml"), ("07:15", "Early", "2 tabs"), ("13:00", "Both", "3 ml"), ("20:30", "Later", "1 tab"), ("Night", "Bedtime", "1 tab")]


# ---------------------------------------------------------------- 4/5. stopped and completed medicines

def test_a_stopped_medicine_stops_reminding_but_keeps_its_history(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Course", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(3))
    backdate(env, med["id"], 3)
    yesterday = TODAY - timedelta(days=1)
    assert take(env.client, h, med["id"], "08:00", yesterday).status_code == 204
    assert take(env.client, h, med["id"], "08:00").status_code == 204            # taken this morning
    assert env.client.post(f"/medicines/{med['id']}/stop", headers=h, json={}).status_code == 200
    report = doses(env.client, h, at="21:00", days_back=2)
    today_list, yesterday_list = report["days"][0]["doses"], report["days"][1]["doses"]
    assert [(d["status"], d["medicine_state"]) for d in today_list] == [("taken", "stopped")]     # this morning's dose stays visible
    assert [d["status"] for d in yesterday_list] == ["taken"]                                      # history is kept
    assert [d["status"] for d in report["days"][2]["doses"]] == ["missed"]                         # an earlier day it was not marked
    assert env.client.get("/reminders/today", headers=h).json()["items"] == []                     # no routine reminder any more
    assert take(env.client, h, med["id"], "08:00", TODAY + timedelta(days=1)).status_code in (404, 422)


def test_stopped_before_today_no_longer_creates_doses_today(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Old", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(5))
    backdate(env, med["id"], 5)
    env.client.post(f"/medicines/{med['id']}/stop", headers=h, json={"stopped_on": days_ago(2)})
    report = doses(env.client, h, at="21:00", days_back=3)
    assert report["days"][0]["doses"] == [] and report["days"][1]["doses"] == []
    assert [d["status"] for d in report["days"][3]["doses"]] == ["missed"]                         # before it was stopped


def test_a_completed_course_makes_no_new_doses_but_keeps_the_past(env):
    h = login(env.client)
    done = add_medicine(env.client, h, name="Done", dose="1 tab", frequency="08:00", duration_days=None, start_date=days_ago(6), end_date=days_ago(2))
    backdate(env, done["id"], 5)
    report = doses(env.client, h, at="21:00", days_back=5)
    got = {d["date"]: [x["status"] for x in d["doses"]] for d in report["days"]}
    assert got[str(TODAY)] == [] and got[days_ago(1)] == [] and got[days_ago(2)] == ["missed"] and got[days_ago(5)] == ["missed"]


def test_a_course_that_has_not_started_has_no_doses(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Later", dose="1 tab", frequency="08:00", duration_days=None, start_date=days_ahead(3), end_date=days_ahead(8))
    assert today_doses(env.client, h) == []


# ---------------------------------------------------------------- 6. taken and missed tracking

def test_pending_then_missed_then_taken_then_undone(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00", duration_days=30, start_date=days_ago(1))
    status = lambda at: today_doses(env.client, h, at)[0]["status"]
    assert status("07:00") == "pending" and status("09:59") == "pending"        # inside the 2-hour grace
    assert status("10:01") == "missed"
    assert take(env.client, h, med["id"], "08:00").status_code == 204
    one = today_doses(env.client, h, "10:01")[0]
    assert one["status"] == "taken" and one["taken_at"]
    assert undo(env.client, h, med["id"], "08:00").status_code == 204
    assert status("10:01") == "missed" and status("07:00") == "pending"


def test_marking_twice_saves_one_record(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00", duration_days=30, start_date=days_ago(1))
    assert take(env.client, h, med["id"], "08:00").status_code == 204
    assert take(env.client, h, med["id"], "08:00").status_code == 204
    with env.Session() as db:
        assert db.query(models.DoseLog).count() == 1


def test_yesterdays_unmarked_dose_is_missed_and_can_be_marked_late(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00", duration_days=30, start_date=days_ago(3))
    backdate(env, med["id"], 3)
    report = doses(env.client, h, at="06:00", days_back=2)
    assert [d["status"] for d in report["days"][0]["doses"]] == ["pending"]
    assert [d["status"] for d in report["days"][1]["doses"]] == ["missed"] and [d["status"] for d in report["days"][2]["doses"]] == ["missed"]
    assert take(env.client, h, med["id"], "08:00", TODAY - timedelta(days=1)).status_code == 204
    assert doses(env.client, h, "06:00", 2)["days"][1]["taken"] == 1


def test_a_dose_that_is_not_on_the_schedule_cannot_be_marked(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00", duration_days=30, start_date=days_ago(1))
    mystery = add_medicine(env.client, h, name="Mystery", dose="5 mg", frequency="as directed", duration_days=30, start_date=days_ago(1))
    assert take(env.client, h, med["id"], "09:00").status_code == 404               # wrong time
    assert take(env.client, h, mystery["id"], "08:00").status_code == 404           # no schedule at all
    assert take(env.client, h, med["id"], "08:00", TODAY + timedelta(days=3)).status_code == 422     # future
    assert take(env.client, h, med["id"], "08:00", TODAY - timedelta(days=90)).status_code == 422    # too old
    assert take(env.client, h, 9999, "08:00").status_code == 404
    with env.Session() as db:
        assert db.query(models.DoseLog).count() == 0


def test_nobody_can_mark_or_see_another_persons_doses(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Mine", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(1))
    other = login(env.client, "other@example.com")
    assert take(env.client, other, med["id"], "08:00").status_code == 404
    assert today_doses(env.client, other) == []
    assert env.client.put(f"/medicines/{med['id']}/times", headers=other, json={"times": ["08:00"]}).status_code == 404
    assert env.client.get("/doses").status_code == 401


def test_bad_time_parameter_is_refused(env):
    h = login(env.client)
    assert env.client.get("/doses?at=25:99", headers=h).status_code == 422
    assert env.client.get("/doses?days_back=99", headers=h).status_code == 422


def test_without_the_current_time_today_is_never_called_missed(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="00:30", duration_days=30, start_date=days_ago(1))
    d = env.client.get("/doses", headers=h).json()
    assert [x["status"] for x in d["days"][0]["doses"]] == ["pending"]
    assert any("current time was not sent" in n for n in d["notes"])


def test_days_before_tracking_began_are_never_called_missed(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00", duration_days=30, start_date=days_ago(5))
    report = doses(env.client, h, at="21:00", days_back=5)
    assert [d["status"] for d in report["days"][0]["doses"]] == ["missed"]                 # today counts from the first view
    assert all(day["doses"] == [] for day in report["days"][1:])                          # the 5 days before were never trackable
    assert any("Earlier days are not counted as missed" in n for n in report["notes"])
    assert take(env.client, h, med["id"], "08:00", TODAY - timedelta(days=2)).status_code == 404   # and cannot be filled in by mistake


def test_tracking_starts_when_the_schedule_becomes_complete(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="BD", duration_days=30, start_date=days_ago(4))
    assert doses(env.client, h, days_back=3)["days"][0]["doses"] == []                    # not scheduled yet, so nothing is tracked
    env.client.put(f"/medicines/{med['id']}/times", headers=h, json={"times": ["08:00", "20:00"]})
    report = doses(env.client, h, at="21:00", days_back=3)
    assert len(report["days"][0]["doses"]) == 2 and all(d["doses"] == [] for d in report["days"][1:])
    with env.Session() as db:
        assert db.query(models.DoseTracking).one().tracked_from == TODAY


def test_deleting_a_medicine_also_removes_its_tracking_row(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="A", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(1))
    doses(env.client, h)
    with env.Session() as db:
        assert db.query(models.DoseTracking).count() == 1
    env.client.delete(f"/medicines/{med['id']}", headers=h)
    with env.Session() as db:
        assert db.query(models.DoseTracking).count() == 0


# ---------------------------------------------------------------- 7. refresh and persistence

def test_taken_doses_survive_a_refresh_and_a_new_session(env):
    from fastapi.testclient import TestClient
    import main
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="08:00 and 20:00", duration_days=30, start_date=days_ago(1))
    take(env.client, h, med["id"], "20:00")
    for client in (env.client, TestClient(main.app)):                                 # same client again, and a brand-new one
        got = {d["slot"]: d["status"] for d in today_doses(client, h, "21:00")}
        assert got == {"08:00": "missed", "20:00": "taken"}
    with env.Session() as db:                                                         # and it is really in the database
        row = db.query(models.DoseLog).one()
        assert (row.medicine_id, row.slot, row.scheduled_date) == (med["id"], "20:00", TODAY)


def test_old_reminder_endpoints_still_answer_as_before(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Vitamin D", dose="1 cap", frequency="morning", duration_days=30, start_date=days_ago(1))
    plan = env.client.get("/reminders/today", headers=h).json()
    assert plan["by_slot"] == {"morning": ["Vitamin D"]}
    assert [r["kind"] for r in env.client.get("/reminders", headers=h).json()] == ["medicine_schedule"]


# ---------------------------------------------------------------- times chosen by the patient

def test_patient_can_choose_times_for_bd_and_they_are_labelled_as_chosen(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="BD", duration_days=30, start_date=days_ago(1))
    assert today_doses(env.client, h) == []
    r = env.client.put(f"/medicines/{med['id']}/times", headers=h, json={"times": ["20:00", "08:00"]})
    assert r.status_code == 200 and r.json()["times"] == ["08:00", "20:00"] and "not a doctor" in r.json()["note"]
    got = today_doses(env.client, h, "06:00")
    assert [(d["label"], d["times_chosen_by_user"]) for d in got] == [("08:00", True), ("20:00", True)]
    item = doses(env.client, h)["plan_items"][0]
    assert item["schedule_status"] == "scheduled" and item["times_chosen_by_user"] and item["slots"] == ["08:00", "20:00"]
    assert env.client.delete(f"/medicines/{med['id']}/times", headers=h).status_code == 204
    assert today_doses(env.client, h) == []


def test_chosen_times_must_match_the_frequency(env):
    h = login(env.client)
    bd = add_medicine(env.client, h, name="BD med", dose="1 tab", frequency="BD", duration_days=30, start_date=days_ago(1))
    put = lambda mid, times: env.client.put(f"/medicines/{mid}/times", headers=h, json={"times": times})
    assert put(bd["id"], ["08:00"]).status_code == 422                       # one time for BD
    assert put(bd["id"], ["08:00", "08:00"]).status_code == 422              # the same time twice
    assert put(bd["id"], ["8am", "20:00"]).status_code == 422                # not a clock time
    assert put(bd["id"], ["08:00", "24:00"]).status_code == 422
    timed = add_medicine(env.client, h, name="Timed", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(1))
    sos = add_medicine(env.client, h, name="SOS med", dose="1 tab", frequency="SOS", duration_days=30, start_date=days_ago(1))
    vague = add_medicine(env.client, h, name="Vague", dose="1 tab", frequency="as directed", duration_days=30, start_date=days_ago(1))
    assert put(timed["id"], ["09:00"]).status_code == 422                    # a time is already saved
    assert put(sos["id"], ["09:00"]).status_code == 422
    assert put(vague["id"], ["09:00"]).status_code == 422                    # unclear frequency is never completed by a guess


def test_if_the_frequency_changes_the_old_chosen_times_stop_counting(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="BD", duration_days=30, start_date=days_ago(1))
    env.client.put(f"/medicines/{med['id']}/times", headers=h, json={"times": ["08:00", "20:00"]})
    with env.Session() as db:
        db.get(models.Medicine, med["id"]).frequency = "TDS"
        db.commit()
    assert today_doses(env.client, h) == []
    issues = doses(env.client, h)["plan_items"][0]["schedule_issues"]
    assert any("no longer match" in i for i in issues)


def test_choosing_times_is_refused_for_a_stopped_medicine(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="Metformin", dose="500 mg", frequency="BD", duration_days=30, start_date=days_ago(2))
    env.client.post(f"/medicines/{med['id']}/stop", headers=h, json={})
    assert env.client.put(f"/medicines/{med['id']}/times", headers=h, json={"times": ["08:00", "20:00"]}).status_code == 409


# ---------------------------------------------------------------- history and privacy

def test_deleting_a_medicine_removes_its_dose_records_but_other_medicines_keep_theirs(env):
    h = login(env.client)
    a = add_medicine(env.client, h, name="A", dose="1 tab", frequency="08:00", duration_days=30, start_date=days_ago(1))
    b = add_medicine(env.client, h, name="B", dose="1 tab", frequency="09:00", duration_days=30, start_date=days_ago(1))
    take(env.client, h, a["id"], "08:00")
    take(env.client, h, b["id"], "09:00")
    assert env.client.delete(f"/medicines/{a['id']}", headers=h).status_code == 204
    with env.Session() as db:
        assert [r.medicine_id for r in db.query(models.DoseLog)] == [b["id"]]


def test_deleting_my_account_removes_dose_records_and_chosen_times(env):
    h = login(env.client)
    med = add_medicine(env.client, h, name="A", dose="1 tab", frequency="BD", duration_days=30, start_date=days_ago(1))
    env.client.put(f"/medicines/{med['id']}/times", headers=h, json={"times": ["08:00", "20:00"]})
    take(env.client, h, med["id"], "08:00")
    r = env.client.post("/me/delete", headers=h, json={"password": "password123"})
    assert r.status_code == 200, r.text
    assert (r.json()["removed"]["dose_logs"], r.json()["removed"]["medicine_times"], r.json()["removed"]["dose_tracking"]) == (1, 1, 1)
    with env.Session() as db:
        assert db.query(models.DoseLog).count() == db.query(models.MedicineTime).count() == db.query(models.DoseTracking).count() == 0


# ---------------------------------------------------------------- 8/9. vaccines

def record(client, h, code, given_on, **extra):
    r = client.post("/vaccinations", headers=h, json={"vaccine_code": code, "given_on": str(given_on), **extra})
    assert r.status_code == 201, r.text


def vaccine_report(client, h):
    r = client.get(f"/vaccines/reminders?on_date={TODAY}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_upcoming_tt2_has_a_date_four_weeks_after_tt1(env):
    h = login(env.client)
    profile(env.client, h, age=28, is_pregnant=True)
    given = TODAY - timedelta(days=10)
    record(env.client, h, "tt_1", given)
    rep = vaccine_report(env.client, h)
    assert [(u["code"], u["due_on"]) for u in rep["upcoming"]] == [("tt_2", str(given + timedelta(days=28)))]
    assert rep["due"] == [] and rep["overdue"] == []                              # TT-1 is recorded, so it is not reminded again


def test_tt2_becomes_due_when_the_date_comes_and_says_since_when(env):
    h = login(env.client)
    profile(env.client, h, age=28, is_pregnant=True)
    record(env.client, h, "tt_1", TODAY - timedelta(days=35))
    rep = vaccine_report(env.client, h)
    assert [(d["code"], d["days_since_due"]) for d in rep["due"]] == [("tt_2", 7)]
    assert "due since" in rep["due"][0]["detail"] and rep["upcoming"] == []


def test_a_recorded_dose_gets_no_reminder_and_no_duplicate(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    before = vaccine_report(env.client, h)
    assert "tt_10y" in [d["code"] for d in before["due"]]
    record(env.client, h, "tt_10y", TODAY - timedelta(days=2))
    after = vaccine_report(env.client, h)
    codes = [x["code"] for x in after["due"] + after["overdue"] + after["upcoming"]]
    assert "tt_10y" not in codes and len(codes) == len(set(codes))
    assert after["recorded_count"] == before["recorded_count"] + 1
    assert env.client.get("/vaccinations", headers=h).json()[0]["vaccine_code"] == "tt_10y"   # the record itself is untouched


def test_a_child_with_no_record_sees_overdue_wording_that_does_not_accuse(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    rep = vaccine_report(env.client, h)
    assert [o["code"] for o in rep["overdue"]] == ["dpt_booster_2"]
    assert "may have been given and not saved" in rep["overdue"][0]["detail"]
    assert [u["code"] for u in rep["upcoming"]] == ["tt_16y"]                     # only the NEXT age group; age only, no invented date
    assert rep["upcoming"][0]["due_on"] is None


def test_a_young_child_sees_only_the_next_age_group(env):
    h = login(env.client)
    profile(env.client, h, age=3)
    assert [u["code"] for u in vaccine_report(env.client, h)["upcoming"]] == ["dpt_booster_2"]


def test_custom_vaccines_never_get_dates_and_never_change_what_is_due(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    before = vaccine_report(env.client, h)
    record(env.client, h, "custom", TODAY - timedelta(days=5), custom_name="Rabies", custom_dose="Dose 2")
    after = vaccine_report(env.client, h)
    assert [x["code"] for x in after["due"] + after["overdue"] + after["upcoming"]] == [x["code"] for x in before["due"] + before["overdue"] + before["upcoming"]]
    assert [(c["vaccine"], c["dose"]) for c in after["custom_records"]] == [("Rabies", "Dose 2")]
    assert any("only a record" in n for n in after["notes"])
    assert all(x["due_on"] is None for x in after["due"] + after["upcoming"])


def test_a_custom_entry_with_the_same_name_does_not_cancel_a_reminder_but_explains(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    record(env.client, h, "custom", TODAY - timedelta(days=5), custom_name="Tetanus toxoid", custom_dose="Booster")
    due = {d["code"]: d for d in vaccine_report(env.client, h)["due"]}
    assert "tt_10y" in due and "custom entry called 'Tetanus toxoid'" in due["tt_10y"]["detail"]


def test_adults_are_told_the_schedule_is_unavailable_and_get_no_overdue_list(env):
    h = login(env.client)
    profile(env.client, h, age=34)
    rep = vaccine_report(env.client, h)
    assert rep["schedule_available"] is False and any("not available" in u for u in rep["unavailable"])
    assert rep["due"] == [] and rep["overdue"] == [] and rep["upcoming"] == []


def test_a_pregnant_adult_still_gets_the_pregnancy_doses_and_the_adult_notice(env):
    h = login(env.client)
    profile(env.client, h, age=30, is_pregnant=True)
    rep = vaccine_report(env.client, h)
    assert [d["code"] for d in rep["due"]] == ["tt_1"] and rep["schedule_available"] is True
    assert any("adult vaccination schedule is not available" in u for u in rep["unavailable"])


def test_without_an_age_the_report_asks_for_it_and_invents_nothing(env):
    h = login(env.client)
    rep = vaccine_report(env.client, h)
    assert rep["due"] == [] and rep["overdue"] == [] and rep["upcoming"] == [] and rep["schedule_available"] is False
    assert any("age" in u.lower() for u in rep["unavailable"])


def test_the_old_reminders_list_keeps_its_vaccine_entries(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    assert ("vaccine", "Tetanus toxoid (TT) (TT at 10 years) is due") in [(r["kind"], r["title"]) for r in env.client.get("/reminders", headers=h).json()]
