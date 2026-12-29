"""Tester för månadsräkningar, delade köp, migrering och lagring."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from auth import (
    local_password_opt_out,
    lockout_remaining,
    password_is_configured,
    passwords_match,
    register_failure,
)
from logic import (
    BILL_FIXED,
    BILL_VARIABLE,
    bill_settlement,
    create_month_from_templates,
    empty_data,
    format_sek,
    mark_month_bills_paid,
    missing_amount_bills,
    new_template,
    normalize_data,
    purchase_balance,
    set_bill_paid,
    settle_up,
)
from storage import (
    StorageError,
    github_enabled,
    load_config,
    load_data,
    persistence_status,
    read_local,
    save_data,
    update_data,
    write_github,
    write_local,
)


def _settings(**overrides):
    settings = empty_data()["settings"]
    settings.update(overrides)
    return settings


def _template(**overrides):
    payload = {
        "name": "Hyra",
        "category": "Boende & Hyra",
        "kind": BILL_FIXED,
        "paid_by": "person1",
        "default_amount": 12500,
        "sort_order": 0,
    }
    payload.update(overrides)
    return new_template(**payload)


def test_format_sek_uses_swedish_grouping():
    assert format_sek(1250) == "1 250 kr"
    assert format_sek(1250.5) == "1 250,50 kr"
    assert format_sek(-80) == "-80 kr"


def test_create_month_copies_fixed_amount_and_leaves_variable_empty():
    data = empty_data()
    data["bill_templates"] = [
        _template(name="Hyra", default_amount=12500, paid_by="person1"),
        _template(
            name="El",
            category="El & Bredband",
            kind=BILL_VARIABLE,
            paid_by="person2",
            default_amount=None,
            sort_order=1,
        ),
    ]
    updated, added, skipped = create_month_from_templates(data, 2026, 12)
    bills = updated["bills"]
    assert added == 2
    assert skipped == 0
    rent = next(bill for bill in bills if bill["name"] == "Hyra")
    electricity = next(bill for bill in bills if bill["name"] == "El")
    assert rent["amount"] == 12500
    assert rent["kind"] == BILL_FIXED
    assert electricity["amount"] is None
    assert electricity["kind"] == BILL_VARIABLE
    assert electricity["paid"] is False


def test_create_month_does_not_duplicate_existing_bills():
    data = empty_data()
    data["bill_templates"] = [_template(), _template(name="El", kind=BILL_VARIABLE, default_amount=None, sort_order=1)]
    data, added, _skipped = create_month_from_templates(data, 2026, 12)
    assert added == 2
    data, added_again, skipped = create_month_from_templates(data, 2026, 12)
    assert added_again == 0
    assert skipped == 2
    assert len(data["bills"]) == 2


def test_missing_amount_detection_and_preliminary_settlement():
    data = empty_data()
    data["bill_templates"] = [
        _template(default_amount=1000),
        _template(name="El", kind=BILL_VARIABLE, default_amount=None, paid_by="person2", sort_order=1),
    ]
    data, _added, _skipped = create_month_from_templates(data, 2026, 12)
    missing = missing_amount_bills(data["bills"])
    assert len(missing) == 1
    assert missing[0]["name"] == "El"
    settle = bill_settlement(data["bills"], data["settings"])
    assert settle["preliminary"] is True
    assert settle["missing_count"] == 1
    assert settle["summary"].startswith("Preliminärt:")
    assert settle["total"] == 1000


def test_bill_settlement_when_both_people_pay_their_own_bills():
    settings = _settings()
    bills = [
        {"name": "Hyra", "amount": 10000, "paid_by": "person1", "paid": False, "legacy_split": None},
        {"name": "El", "amount": 2000, "paid_by": "person2", "paid": True, "legacy_split": None},
    ]
    settle = bill_settlement(bills, settings)
    # Totalt 12 000, varje andel 6 000. Jimmy har betalat 10 000, Viktoria 2 000.
    assert settle["person1_paid"] == 10000
    assert settle["person2_paid"] == 2000
    assert settle["person1_share"] == 6000
    assert settle["amount"] == 4000
    assert settle["summary"] == "Viktoria swishar Jimmy 4 000 kr"
    assert settle["preliminary"] is False


def test_global_split_changes_bill_settlement():
    settings = _settings(person1_share=60)
    bills = [
        {"name": "Hyra", "amount": 1000, "paid_by": "person1", "legacy_split": None},
        {"name": "El", "amount": 1000, "paid_by": "person2", "legacy_split": None},
    ]
    settle = bill_settlement(bills, settings)
    # Jimmy ska stå för 1 200 och har betalat 1 000, så han swishar 200.
    assert settle["person1_share"] == 1200
    assert settle["summary"] == "Jimmy swishar Viktoria 200 kr"


def test_legacy_split_on_migrated_bill_is_honored():
    settings = _settings()
    bills = [
        {"name": "Present", "amount": 300, "paid_by": "person1", "legacy_split": "person2"},
    ]
    settle = bill_settlement(bills, settings)
    assert settle["person2_share"] == 300
    assert settle["summary"] == "Viktoria swishar Jimmy 300 kr"


def test_purchase_balance_and_settle_up():
    data = empty_data()
    data["purchases"] = [
        {
            "id": "p1",
            "date": "2026-12-02",
            "description": "ICA",
            "amount": 400,
            "paid_by": "person1",
            "split": "equal",
        },
        {
            "id": "p2",
            "date": "2026-12-03",
            "description": "Lunch",
            "amount": 200,
            "paid_by": "person2",
            "split": "person1",
        },
    ]
    balance = purchase_balance(data["purchases"], data["settlements"], data["settings"])
    # ICA: Viktoria är skyldig 200. Lunch bara Jimmy: Jimmy är skyldig 200. Saldo 0.
    assert balance["direction"] == "even"

    data["purchases"] = data["purchases"][:1]
    balance = purchase_balance(data["purchases"], [], data["settings"])
    assert balance["summary"] == "Viktoria är skyldig Jimmy 200 kr"

    updated, payment = settle_up(data, on_date="2026-12-29")
    assert payment is not None
    assert payment["amount"] == 200
    assert payment["from_person"] == "person2"
    after = purchase_balance(updated["purchases"], updated["settlements"], updated["settings"])
    assert after["direction"] == "even"
    assert len(updated["settlements"]) == 1


def test_migration_maps_fixed_expenses_to_bills_and_one_offs_to_purchases():
    raw = {
        "version": 1,
        "settings": {"person1_name": "Jimmy", "person2_name": "Sambo", "person1_share": 50},
        "expenses": [
            {
                "id": "rent",
                "year": 2026,
                "month": 11,
                "category": "Boende & Hyra",
                "amount": 12500,
                "paid_by": "person1",
                "split": "default",
                "description": "Hyra",
                "paid": True,
                "fixed": True,
            },
            {
                "id": "ica",
                "year": 2026,
                "month": 11,
                "category": "Mat & Dagligvaror",
                "amount": 400,
                "paid_by": "Sambo",
                "split": "Sambo",
                "description": "ICA",
                "paid": True,
                "fixed": False,
            },
        ],
    }
    data = normalize_data(raw)
    assert data["version"] == 2
    assert data["settings"]["person2_name"] == "Viktoria"
    assert len(data["bill_templates"]) == 1
    assert data["bill_templates"][0]["name"] == "Hyra"
    assert data["bills"][0]["amount"] == 12500
    assert data["bills"][0]["paid_by"] == "person1"
    assert len(data["purchases"]) == 1
    assert data["purchases"][0]["paid_by"] == "person2"
    assert data["purchases"][0]["split"] == "person2"
    assert data["purchases"][0]["amount"] == 400
    assert len(data["legacy_expenses"]) == 2

    again = normalize_data(data)
    assert len(again["bills"]) == 1
    assert len(again["purchases"]) == 1


def test_custom_second_person_name_is_preserved():
    data = normalize_data({"settings": {"person2_name": "Alex"}, "expenses": []})
    assert data["settings"]["person2_name"] == "Alex"


def test_local_storage_roundtrip(tmp_path: Path):
    path = tmp_path / "expenses.json"
    config = {
        "GITHUB_TOKEN": "",
        "GITHUB_REPO": "",
        "GITHUB_BRANCH": "main",
        "DATA_PATH": str(path),
    }
    data = empty_data()
    data["bill_templates"].append(_template(name="Bredband", default_amount=199.5))
    saved = save_data(data, config)
    loaded = load_data(config)
    assert path.exists()
    assert saved["bill_templates"][0]["default_amount"] == 199.5
    assert loaded["bill_templates"][0]["name"] == "Bredband"
    assert persistence_status(config)["mode"] == "local"
    assert github_enabled(config) is False


def test_read_local_creates_file_when_missing(tmp_path: Path):
    path = tmp_path / "nested" / "expenses.json"
    config = {"DATA_PATH": str(path), "GITHUB_TOKEN": "", "GITHUB_REPO": ""}
    data = read_local(config)
    assert path.exists()
    assert data["settings"]["person1_name"] == "Jimmy"
    assert data["version"] == 2


def test_write_local_is_atomic_and_normalized(tmp_path: Path):
    path = tmp_path / "expenses.json"
    config = {"DATA_PATH": str(path)}
    write_local({"settings": {"person1_share": 70}, "bills": []}, config)
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert parsed["settings"]["person1_share"] == 70
    assert parsed["version"] == 2


def _github_config(tmp_path: Path) -> dict:
    return {
        "GITHUB_TOKEN": "test-token",
        "GITHUB_REPO": "Dymarkowski/Bogfors-ekonomi-data",
        "GITHUB_BRANCH": "main",
        "GITHUB_DATA_PATH": "expenses.json",
        "DATA_PATH": str(tmp_path / "expenses.json"),
    }


def test_github_read_and_write_updates_sha(tmp_path: Path):
    config = _github_config(tmp_path)
    remote = empty_data()
    encoded = json.dumps(remote).encode("utf-8")
    import base64

    get_payload = {
        "sha": "sha-1",
        "encoding": "base64",
        "content": base64.b64encode(encoded).decode("ascii"),
    }
    get_response = Mock(status_code=200)
    get_response.json.return_value = get_payload
    put_response = Mock(status_code=200, text="ok")
    put_response.json.return_value = {"content": {"sha": "sha-2"}}

    with patch("storage.requests.get", return_value=get_response) as get_mock, patch(
        "storage.requests.put", return_value=put_response
    ) as put_mock:
        loaded = load_data(config)
        loaded["bill_templates"].append(_template(name="El", kind=BILL_VARIABLE, default_amount=None))
        save_data(loaded, config, message="test")

    assert loaded["settings"]["person1_name"] == "Jimmy"
    assert get_mock.called
    put_body = put_mock.call_args.kwargs["json"]
    assert put_body["sha"] == "sha-1"
    assert put_body["branch"] == "main"
    get_url = get_mock.call_args.args[0]
    assert get_url.endswith("/repos/Dymarkowski/Bogfors-ekonomi-data/contents/expenses.json")


def test_github_write_retries_on_conflict(tmp_path: Path):
    config = _github_config(tmp_path)
    import base64

    def file_payload(sha: str) -> dict:
        content = base64.b64encode(json.dumps(empty_data()).encode("utf-8")).decode("ascii")
        return {"sha": sha, "encoding": "base64", "content": content}

    get_first = Mock(status_code=200)
    get_first.json.return_value = file_payload("old-sha")
    get_second = Mock(status_code=200)
    get_second.json.return_value = file_payload("new-sha")
    conflict = Mock(status_code=409, text="conflict")
    success = Mock(status_code=200, text="ok")

    with patch("storage.requests.get", side_effect=[get_first, get_second]), patch(
        "storage.requests.put", side_effect=[conflict, success]
    ) as put_mock, patch("storage.time.sleep"):
        write_github(empty_data(), config, message="retry")

    assert put_mock.call_count == 2
    assert put_mock.call_args_list[0].kwargs["json"]["sha"] == "old-sha"
    assert put_mock.call_args_list[1].kwargs["json"]["sha"] == "new-sha"


def test_github_write_raises_after_repeated_conflicts(tmp_path: Path):
    config = _github_config(tmp_path)
    import base64

    payload = {
        "sha": "sha",
        "encoding": "base64",
        "content": base64.b64encode(json.dumps(empty_data()).encode("utf-8")).decode("ascii"),
    }
    get_response = Mock(status_code=200)
    get_response.json.return_value = payload
    conflict = Mock(status_code=409, text="conflict")

    with patch("storage.requests.get", return_value=get_response), patch(
        "storage.requests.put", return_value=conflict
    ), patch("storage.time.sleep"):
        with pytest.raises(StorageError):
            write_github(empty_data(), config)


def test_github_missing_file_is_treated_as_empty_data(tmp_path: Path):
    config = _github_config(tmp_path)
    missing = Mock(status_code=404, text="not found")
    with patch("storage.requests.get", return_value=missing) as get_mock, patch("storage.requests.put") as put_mock:
        data = load_data(config)
    assert data["bills"] == []
    assert data["settings"]["person1_name"] == "Jimmy"
    assert get_mock.called
    put_mock.assert_not_called()


def test_github_creates_file_on_first_save(tmp_path: Path):
    config = _github_config(tmp_path)
    missing = Mock(status_code=404, text="not found")
    created = Mock(status_code=201, text="created")
    with patch("storage.requests.get", return_value=missing), patch(
        "storage.requests.put", return_value=created
    ) as put_mock:
        save_data(empty_data(), config, message="Skapa expenses.json")
    put_url = put_mock.call_args.args[0]
    assert put_url.endswith("/repos/Dymarkowski/Bogfors-ekonomi-data/contents/expenses.json")
    assert "sha" not in put_mock.call_args.kwargs["json"]


def test_github_data_path_and_repo_are_configurable():
    config = load_config(
        {
            "GITHUB_TOKEN": "token",
            "GITHUB_REPO": "Dymarkowski/Bogfors-ekonomi-data",
            "GITHUB_BRANCH": "main",
            "GITHUB_DATA_PATH": "bogfors/expenses.json",
        }
    )
    assert config["GITHUB_DATA_PATH"] == "bogfors/expenses.json"
    status = persistence_status(config)
    assert "Bogfors-ekonomi-data" in status["detail"]


def test_password_match_uses_exact_secret():
    assert passwords_match("hemligt", "hemligt")
    assert not passwords_match("fel", "hemligt")


def test_password_required_unless_explicit_local_opt_out():
    assert password_is_configured({"APP_PASSWORD": "abc", "DEV_NO_PASSWORD": False})
    assert local_password_opt_out({"APP_PASSWORD": "", "DEV_NO_PASSWORD": True})
    assert not local_password_opt_out({"APP_PASSWORD": "abc", "DEV_NO_PASSWORD": True})


def _month_with_bills(count: int = 12) -> dict:
    data = empty_data()
    for index in range(count):
        kind = BILL_VARIABLE if index % 3 == 0 else BILL_FIXED
        data["bill_templates"].append(
            new_template(
                name=f"Räkning {index + 1}",
                category="Övrigt",
                kind=kind,
                paid_by="person1" if index % 2 == 0 else "person2",
                default_amount=None if kind == BILL_VARIABLE else 100 + index,
                sort_order=index,
            )
        )
    data, _added, _skipped = create_month_from_templates(data, 2026, 12)
    for bill in data["bills"]:
        if bill["amount"] is None:
            bill["amount"] = 250
    return data


def test_many_sequential_toggles_persist(tmp_path: Path):
    path = tmp_path / "expenses.json"
    config = {"GITHUB_TOKEN": "", "GITHUB_REPO": "", "DATA_PATH": str(path)}
    data = _month_with_bills(12)
    save_data(data, config)
    bill_ids = [bill["id"] for bill in load_data(config)["bills"]]
    for bill_id in bill_ids:
        update_data(lambda latest, current_id=bill_id: set_bill_paid(latest, current_id, True), config)
    loaded = load_data(config)
    assert len(loaded["bills"]) == 12
    assert all(bill["paid"] for bill in loaded["bills"])
    assert all(bill["amount"] is not None for bill in loaded["bills"])


def test_stale_snapshot_does_not_wipe_earlier_toggle(tmp_path: Path):
    path = tmp_path / "expenses.json"
    config = {"GITHUB_TOKEN": "", "GITHUB_REPO": "", "DATA_PATH": str(path)}
    data = _month_with_bills(4)
    save_data(data, config)
    first_id = data["bills"][0]["id"]
    second_id = data["bills"][1]["id"]

    update_data(lambda latest: set_bill_paid(latest, first_id, True), config)
    update_data(lambda latest: set_bill_paid(latest, second_id, True), config)

    loaded = load_data(config)
    paid = {bill["id"]: bill["paid"] for bill in loaded["bills"]}
    assert paid[first_id] is True
    assert paid[second_id] is True


def test_bulk_mark_month_paid_and_undo():
    data = _month_with_bills(6)
    marked = mark_month_bills_paid(data, 2026, 12, True)
    assert all(bill["paid"] for bill in marked["bills"])
    only_person1 = mark_month_bills_paid(data, 2026, 12, True, "person1")
    assert all(bill["paid"] for bill in only_person1["bills"] if bill["paid_by"] == "person1")
    assert all(not bill["paid"] for bill in only_person1["bills"] if bill["paid_by"] == "person2")
    undone = mark_month_bills_paid(marked, 2026, 12, False)
    assert all(not bill["paid"] for bill in undone["bills"])
    assert all(bill["amount"] is not None for bill in undone["bills"])


def test_lockout_after_repeated_failures():
    attempts = 0
    locked_until = 0.0
    now = 1_000.0
    for _ in range(5):
        attempts, locked_until = register_failure(attempts, now=now)
    assert attempts == 5
    assert lockout_remaining(attempts, locked_until, now=now) > 0
    assert lockout_remaining(attempts, locked_until, now=locked_until + 1) == 0
