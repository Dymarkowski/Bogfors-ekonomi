"""Tester för avräkning, fördelning, fasta utgifter och lagring."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from logic import (
    copy_fixed_expenses,
    empty_data,
    expense_shares,
    format_sek,
    new_expense,
    normalize_data,
    settlement,
)
from auth import (
    local_password_opt_out,
    lockout_remaining,
    password_is_configured,
    passwords_match,
    register_failure,
)
from storage import (
    StorageError,
    github_enabled,
    load_config,
    load_data,
    persistence_status,
    read_local,
    save_data,
    write_github,
    write_local,
)


def _settings(**overrides):
    settings = empty_data()["settings"]
    settings.update(overrides)
    return settings


def _expense(**overrides):
    payload = {
        "year": 2026,
        "month": 12,
        "category": "Boende & Hyra",
        "amount": 1000,
        "paid_by": "person1",
        "split": "default",
        "description": "Hyra",
        "paid": True,
        "fixed": True,
    }
    payload.update(overrides)
    return new_expense(**payload)


def test_format_sek_uses_swedish_grouping():
    assert format_sek(1250) == "1 250 kr"
    assert format_sek(1250.5) == "1 250,50 kr"
    assert format_sek(0) == "0 kr"
    assert format_sek(-80) == "-80 kr"


def test_default_split_is_fifty_fifty():
    expense = _expense(amount=1000, split="default")
    assert expense_shares(expense, _settings()) == (500.0, 500.0)


def test_income_based_split_and_full_person_split():
    settings = _settings(person1_share=60)
    shared = _expense(amount=1000, split="default")
    only_p1 = _expense(amount=400, split="person1")
    only_p2 = _expense(amount=250, split="person2")

    assert expense_shares(shared, settings) == (600.0, 400.0)
    assert expense_shares(only_p1, settings) == (400.0, 0.0)
    assert expense_shares(only_p2, settings) == (0.0, 250.0)


def test_split_rounding_keeps_total_amount():
    settings = _settings(person1_share=33)
    share1, share2 = expense_shares(_expense(amount=10.00, split="default"), settings)
    assert round(share1 + share2, 2) == 10.00


def test_settlement_when_one_person_paid_everything():
    settings = _settings()
    expenses = [
        _expense(amount=1000, paid_by="person1", paid=True, description="Hyra"),
        _expense(amount=200, paid_by="person1", paid=True, category="Mat & Dagligvaror", description="ICA"),
    ]
    result = settlement(expenses, settings, paid_only=True)

    assert result["total"] == 1200
    assert result["person1_paid"] == 1200
    assert result["person2_paid"] == 0
    assert result["person1_share"] == 600
    assert result["person2_share"] == 600
    assert result["amount"] == 600
    assert result["direction"] == "person2_pays_person1"
    assert "Viktoria ska swisha Jimmy 600 kr." == result["summary"]


def test_settlement_ignores_unpaid_expenses_by_default():
    settings = _settings()
    expenses = [
        _expense(amount=800, paid_by="person1", paid=True),
        _expense(amount=400, paid_by="person2", paid=False, description="El"),
    ]
    result = settlement(expenses, settings, paid_only=True)

    assert result["unpaid_total"] == 400
    assert result["settled_total"] == 800
    assert result["amount"] == 400
    assert result["direction"] == "person2_pays_person1"


def test_settlement_even_when_both_paid_their_share():
    settings = _settings()
    expenses = [
        _expense(amount=500, paid_by="person1", paid=True),
        _expense(amount=500, paid_by="person2", paid=True, description="Mat"),
    ]
    result = settlement(expenses, settings)
    assert result["direction"] == "even"
    assert result["amount"] == 0
    assert "Ingen behöver swisha" in result["summary"]


def test_settlement_with_personal_expense():
    settings = _settings(person1_name="Jimmy", person2_name="Alex")
    expenses = [
        _expense(amount=1000, paid_by="person1", split="default", paid=True),
        _expense(amount=300, paid_by="person1", split="person2", paid=True, description="Present"),
    ]
    result = settlement(expenses, settings)
    # Jimmy lade ut 1300. Hans andel: 500 + 0 = 500. Alex ska swisha 800.
    assert result["person1_share"] == 500
    assert result["person2_share"] == 800
    assert result["amount"] == 800
    assert result["summary"] == "Alex ska swisha Jimmy 800 kr."


def test_copy_fixed_expenses_resets_paid_and_skips_duplicates():
    data = empty_data()
    november_fixed = _expense(year=2026, month=11, paid=True, description="Hyra", amount=12500)
    november_once = _expense(
        year=2026,
        month=11,
        paid=True,
        fixed=False,
        description="Konsert",
        category="Nöje & Restaurang",
        amount=450,
    )
    already_copied = _expense(year=2026, month=12, paid=True, description="Hyra", amount=12500)
    data["expenses"] = [november_fixed, november_once, already_copied]

    updated, copied = copy_fixed_expenses(data, target_year=2026, target_month=12)
    december = [e for e in updated["expenses"] if e["month"] == 12]

    assert copied == 0
    assert len(december) == 1

    data["expenses"] = [november_fixed, november_once]
    updated, copied = copy_fixed_expenses(data, target_year=2026, target_month=12)
    december = [e for e in updated["expenses"] if e["month"] == 12]

    assert copied == 1
    assert len(december) == 1
    assert december[0]["description"] == "Hyra"
    assert december[0]["paid"] is False
    assert december[0]["fixed"] is True
    assert december[0]["id"] != november_fixed["id"]
    assert december[0]["amount"] == 12500


def test_copy_fixed_expenses_from_december_to_january():
    data = empty_data()
    data["expenses"] = [_expense(year=2026, month=12, paid=True, description="Hyra")]
    updated, copied = copy_fixed_expenses(data, target_year=2027, target_month=1)
    january = [e for e in updated["expenses"] if e["year"] == 2027 and e["month"] == 1]
    assert copied == 1
    assert january[0]["paid"] is False


def test_normalize_data_repairs_missing_fields():
    raw = {"settings": {"person1_name": "Jimmy"}, "expenses": [{"amount": "nope"}]}
    data = normalize_data(raw)
    assert data["settings"]["person2_name"] == "Viktoria"
    assert data["expenses"] == []
    assert "Boende & Hyra" in data["settings"]["categories"]


def test_old_default_name_sambo_migrates_without_breaking_expenses():
    raw = {
        "settings": {"person1_name": "Jimmy", "person2_name": "Sambo", "person1_share": 50},
        "expenses": [
            {
                "id": "old-1",
                "year": 2026,
                "month": 12,
                "category": "Mat & Dagligvaror",
                "amount": 400,
                "paid_by": "Sambo",
                "split": "Sambo",
                "description": "ICA",
                "paid": True,
                "fixed": False,
            },
            {
                "id": "old-2",
                "year": 2026,
                "month": 12,
                "category": "Boende & Hyra",
                "amount": 1000,
                "paid_by": "person2",
                "split": "default",
                "description": "Hyra",
                "paid": True,
                "fixed": True,
            },
        ],
    }
    data = normalize_data(raw)
    assert data["settings"]["person2_name"] == "Viktoria"
    assert data["expenses"][0]["paid_by"] == "person2"
    assert data["expenses"][0]["split"] == "person2"
    assert data["expenses"][1]["paid_by"] == "person2"
    result = settlement(data["expenses"], data["settings"])
    assert result["person2_paid"] == 1400
    assert "Jimmy ska swisha Viktoria" in result["summary"]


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
    data["expenses"].append(_expense(amount=199.5, description="Bredband", paid=False))

    saved = save_data(data, config)
    loaded = load_data(config)

    assert path.exists()
    assert saved["expenses"][0]["amount"] == 199.5
    assert loaded["expenses"][0]["description"] == "Bredband"
    assert persistence_status(config)["mode"] == "local"
    assert github_enabled(config) is False


def test_read_local_creates_file_when_missing(tmp_path: Path):
    path = tmp_path / "nested" / "expenses.json"
    config = {"DATA_PATH": str(path), "GITHUB_TOKEN": "", "GITHUB_REPO": ""}
    data = read_local(config)
    assert path.exists()
    assert data["settings"]["person1_name"] == "Jimmy"


def test_write_local_is_atomic_and_normalized(tmp_path: Path):
    path = tmp_path / "expenses.json"
    config = {"DATA_PATH": str(path)}
    write_local({"settings": {"person1_share": 70}, "expenses": []}, config)
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert parsed["settings"]["person1_share"] == 70
    assert parsed["version"] == 1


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
        loaded["expenses"].append(_expense(description="El", amount=640, paid=False, fixed=True))
        save_data(loaded, config, message="test")

    assert loaded["settings"]["person1_name"] == "Jimmy"
    assert get_mock.called
    put_body = put_mock.call_args.kwargs["json"]
    assert put_body["sha"] == "sha-1"
    assert put_body["branch"] == "main"
    assert persistence_status(config)["mode"] == "github"
    get_url = get_mock.call_args.args[0]
    assert get_url.endswith("/repos/Dymarkowski/Bogfors-ekonomi-data/contents/expenses.json")
    assert not (tmp_path / "expenses.json").exists()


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

    with patch("storage.requests.get", return_value=missing) as get_mock, patch(
        "storage.requests.put"
    ) as put_mock:
        data = load_data(config)

    assert data["expenses"] == []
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
    assert put_mock.call_args.kwargs["json"]["branch"] == "main"


def test_github_data_path_and_repo_are_configurable():
    config = load_config(
        {
            "GITHUB_TOKEN": "token",
            "GITHUB_REPO": "Dymarkowski/Bogfors-ekonomi-data",
            "GITHUB_BRANCH": "main",
            "GITHUB_DATA_PATH": "bogfors/expenses.json",
        }
    )
    assert config["GITHUB_REPO"] == "Dymarkowski/Bogfors-ekonomi-data"
    assert config["GITHUB_DATA_PATH"] == "bogfors/expenses.json"
    status = persistence_status(config)
    assert "Bogfors-ekonomi-data" in status["detail"]
    assert "bogfors/expenses.json" in status["detail"]


def test_password_match_uses_exact_secret():
    assert passwords_match("hemligt", "hemligt")
    assert not passwords_match("fel", "hemligt")
    assert not passwords_match("hemligt ", "hemligt")


def test_password_required_unless_explicit_local_opt_out():
    assert password_is_configured({"APP_PASSWORD": "abc", "DEV_NO_PASSWORD": False})
    assert not local_password_opt_out({"APP_PASSWORD": "", "DEV_NO_PASSWORD": False})
    assert local_password_opt_out({"APP_PASSWORD": "", "DEV_NO_PASSWORD": True})
    assert not local_password_opt_out({"APP_PASSWORD": "abc", "DEV_NO_PASSWORD": True})


def test_lockout_after_repeated_failures():
    attempts = 0
    locked_until = 0.0
    now = 1_000.0
    for _ in range(5):
        attempts, locked_until = register_failure(attempts, now=now)
    assert attempts == 5
    assert lockout_remaining(attempts, locked_until, now=now) > 0
    assert lockout_remaining(attempts, locked_until, now=locked_until + 1) == 0
