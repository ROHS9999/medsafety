"""Step 4: text that belongs in another box is moved out of the medicine name, and nothing is invented."""
import pytest

import reading_job
from checker import check_medicine, is_written
from name_cleaner import split_name
from reader import PrescriptionRead, ReadMedicine
from test_reading import client, login_as, upload  # noqa: F401  (client is a fixture)

EMPTY = {"strength": None, "dose": None, "frequency": None, "duration": None}


def split(name, written=None, **boxes):
    written = written or name
    return split_name(name, {**EMPTY, **boxes}, lambda piece: is_written(piece, written))


@pytest.mark.parametrize("name, expected_name, expected", [
    ("Tab Dolo 650 mg 1-0-1 x 5 days", "Tab Dolo", {"strength": "650 mg", "frequency": "1-0-1", "duration": "x 5 days"}),
    ("Cap Azithral 500 1 OD x 3 days", "Cap Azithral 500", {"frequency": "1 OD", "duration": "x 3 days"}),
    ("Paracetamol 1 tab 500 mg TDS", "Paracetamol", {"dose": "1 tab", "strength": "500 mg", "frequency": "TDS"}),
    ("Augmentin 625 Duo after food", "Augmentin 625 Duo", {"frequency": "after food"}),
    ("Metformin 500 mg 1-0-1 after food for 2 weeks", "Metformin", {"strength": "500 mg", "frequency": "1-0-1 after food", "duration": "for 2 weeks"}),
    ("1. Tab Dolo", "Tab Dolo", {}),
])
def test_pieces_are_moved_out_of_the_name(name, expected_name, expected):
    result = split(name)
    assert result.name == expected_name
    assert {key: result.values[key] for key in expected} == expected
    assert set(result.moved) == set(expected)


def test_a_clean_name_is_left_alone_and_a_bare_number_stays():
    result = split("Tab Dolo 650")
    assert (result.name, result.moved) == ("Tab Dolo 650", [])


def test_a_box_that_already_has_the_same_value_is_not_filled_twice():
    result = split("Metformin 500 mg BD", strength="500 mg")
    assert result.name == "Metformin" and result.values["strength"] == "500 mg" and result.values["frequency"] == "BD"
    assert result.moved == ["frequency"]


def test_a_different_value_is_never_overwritten_and_the_text_stays_in_the_name():
    result = split("Dolo 650 mg", strength="500 mg")
    assert result.name == "Dolo 650 mg" and result.values["strength"] == "500 mg"


def test_text_that_is_not_in_the_written_line_is_not_moved():
    result = split("Tab Dolo 650 mg 1-0-1", written="Tab Dolo")
    assert result.name == "Tab Dolo 650 mg 1-0-1" and result.moved == []


def test_a_name_that_would_be_empty_keeps_the_original():
    assert split("1-0-1").name == "1-0-1"
    assert split("500 mg").name == "500 mg"


def test_check_medicine_uses_the_cleaned_name_and_keeps_it_clear():
    med = ReadMedicine(written_text="1. Tab Dolo 650 mg 1-1-1 x 5 days", name="Tab Dolo 650 mg 1-1-1 x 5 days",
                       strength=None, dose=None, frequency=None, duration=None, unclear=False)
    checked = check_medicine(med)
    assert (checked.name, checked.strength, checked.frequency, checked.duration) == ("Tab Dolo", "650 mg", "1-1-1", "x 5 days")
    assert checked.unclear is False and checked.problems == []


def test_a_mixed_name_is_saved_split_and_the_salt_is_still_found(client, monkeypatch):
    mixed = PrescriptionRead(prescription_date="05/10/2026", doctor_name=None, medicine_lines_on_page=1, medicines=[
        ReadMedicine(written_text="Tab Dolo 650 mg 1-1-1 x 5 days", name="Tab Dolo 650 mg 1-1-1 x 5 days",
                     strength=None, dose=None, frequency=None, duration=None, unclear=False)])
    monkeypatch.setattr(reading_job, "read_with_ai", lambda path: mixed)
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    [saved] = client.get(f"/prescriptions/{pid}/medicines", headers=h).json()
    assert (saved["name"], saved["strength"], saved["frequency"], saved["duration_text"]) == ("Tab Dolo", "650 mg", "1-1-1", "x 5 days")
    assert saved["salt_name"] and "paracetamol" in saved["salt_name"].lower()
    assert saved["written_text"] == "Tab Dolo 650 mg 1-1-1 x 5 days" and saved["unclear"] is False
