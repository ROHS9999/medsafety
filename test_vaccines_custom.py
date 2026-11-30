"""Custom vaccines: a vaccine that is not in the schedule is saved with its own name and dose."""
from test_vaccines import TODAY, days_ago, env, login, profile  # noqa: F401  (env is a fixture)


def post(env, h, **body):
    return env.client.post("/vaccinations", headers=h, json={"vaccine_code": "custom", "given_on": days_ago(3), **body})


def test_custom_vaccine_is_saved_and_listed(env):
    h = login(env.client)
    response = post(env, h, custom_name="Rabies", custom_dose="Second dose", note="Dog bite")
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["vaccine"], body["dose"], body["is_custom"], body["note"]) == ("Rabies", "Second dose", True, "Dog bite")
    listed = env.client.get("/vaccinations", headers=h).json()
    assert [(r["vaccine"], r["dose"], r["is_custom"]) for r in listed] == [("Rabies", "Second dose", True)]


def test_custom_name_is_required(env):
    h = login(env.client)
    assert post(env, h).status_code == 422
    assert post(env, h, custom_name="   ").status_code == 422


def test_dose_is_optional_and_duplicates_are_refused(env):
    h = login(env.client)
    assert post(env, h, custom_name="Influenza").status_code == 201
    assert post(env, h, custom_name="influenza").status_code == 409
    assert post(env, h, custom_name="Influenza", custom_dose="Booster").status_code == 201


def test_schedule_vaccine_cannot_carry_custom_fields(env):
    h = login(env.client)
    response = env.client.post("/vaccinations", headers=h, json={"vaccine_code": "tt_1", "given_on": days_ago(3), "custom_name": "Rabies"})
    assert response.status_code == 422
    ok = env.client.post("/vaccinations", headers=h, json={"vaccine_code": "tt_1", "given_on": days_ago(3)})
    assert ok.status_code == 201 and ok.json()["is_custom"] is False


def test_custom_future_date_refused_and_other_users_cannot_see_it(env):
    h = login(env.client)
    assert post(env, h, custom_name="HPV", given_on=str(TODAY.replace(year=TODAY.year + 1))).status_code == 422
    assert post(env, h, custom_name="HPV").status_code == 201
    other = login(env.client, "other@example.com")
    assert env.client.get("/vaccinations", headers=other).json() == []


def test_custom_doses_do_not_change_what_is_due(env):
    h = login(env.client)
    profile(env.client, h, is_pregnant=True)
    before = env.client.get("/vaccines", headers=h).json()["items"]
    post(env, h, custom_name="COVID-19", custom_dose="Booster")
    assert env.client.get("/vaccines", headers=h).json()["items"] == before
