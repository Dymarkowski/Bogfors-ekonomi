"""Beräkningslogik för Utgiftskollen / Dyfors Ekonomi."""

from __future__ import annotations

import copy
import uuid
from datetime import date, datetime, timezone
from typing import Any

DEFAULT_CATEGORIES = [
    "Boende & Hyra",
    "Mat & Dagligvaror",
    "El & Bredband",
    "Transport & Bil",
    "Försäkringar",
    "Prenumerationer",
    "Nöje & Restaurang",
    "Hem & Inredning",
    "Övrigt",
]

MONTH_NAMES = [
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
]

SPLIT_DEFAULT = "default"
SPLIT_EQUAL = "equal"
SPLIT_PERSON1 = "person1"
SPLIT_PERSON2 = "person2"
VALID_SPLITS = {SPLIT_DEFAULT, SPLIT_EQUAL, SPLIT_PERSON1, SPLIT_PERSON2}
VALID_PAYERS = {"person1", "person2"}
BILL_FIXED = "fixed"
BILL_VARIABLE = "variable"
VALID_BILL_KINDS = {BILL_FIXED, BILL_VARIABLE}

DATA_VERSION = 2


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_settings() -> dict[str, Any]:
    return {
        "person1_name": "Jimmy",
        "person2_name": "Viktoria",
        "person1_share": 50.0,
        "categories": list(DEFAULT_CATEGORIES),
    }


def empty_data() -> dict[str, Any]:
    return {
        "version": DATA_VERSION,
        "settings": default_settings(),
        "bill_templates": [],
        "bills": [],
        "purchases": [],
        "settlements": [],
        "legacy_expenses": [],
    }


def format_sek(amount: float, *, decimals: bool | None = None) -> str:
    """Formatera belopp som svensk valuta, t.ex. '1 250 kr' eller '1 250,50 kr'."""
    value = round(float(amount) + 0.0, 2)
    negative = value < 0
    value = abs(value)
    whole = int(value)
    ore = int(round((value - whole) * 100))
    if ore == 100:
        whole += 1
        ore = 0

    grouped = f"{whole:,}".replace(",", " ")
    show_decimals = decimals if decimals is not None else ore != 0
    if show_decimals:
        text = f"{grouped},{ore:02d} kr"
    else:
        text = f"{grouped} kr"
    return f"-{text}" if negative else text


def month_label(year: int, month: int) -> str:
    return f"{MONTH_NAMES[month - 1]} {year}"


def month_name(month: int) -> str:
    return MONTH_NAMES[month - 1]


def person_name(settings: dict[str, Any], person_key: str) -> str:
    if person_key == "person1":
        return str(settings.get("person1_name") or "Jimmy")
    if person_key == "person2":
        return str(settings.get("person2_name") or "Viktoria")
    return person_key


def other_person(person_key: str) -> str:
    return "person2" if person_key == "person1" else "person1"


def person1_share_percent(settings: dict[str, Any]) -> float:
    try:
        share = float(settings.get("person1_share", 50.0))
    except (TypeError, ValueError):
        share = 50.0
    return min(100.0, max(0.0, share))


def split_label(split: str, settings: dict[str, Any]) -> str:
    p1 = person_name(settings, "person1")
    p2 = person_name(settings, "person2")
    share1 = person1_share_percent(settings)
    share2 = 100.0 - share1
    if split == SPLIT_EQUAL:
        return "Dela lika"
    if split == SPLIT_PERSON1:
        return f"Bara {p1}"
    if split == SPLIT_PERSON2:
        return f"Bara {p2}"
    return f"Standard ({share1:.0f}/{share2:.0f})"


def split_shares(amount: float, split: str, settings: dict[str, Any]) -> tuple[float, float]:
    value = round(float(amount or 0.0), 2)
    if split == SPLIT_PERSON1:
        return value, 0.0
    if split == SPLIT_PERSON2:
        return 0.0, value
    if split == SPLIT_EQUAL:
        share1 = round(value / 2.0, 2)
        return share1, round(value - share1, 2)
    share1 = round(value * person1_share_percent(settings) / 100.0, 2)
    return share1, round(value - share1, 2)


def normalize_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    settings = default_settings()
    if not isinstance(raw, dict):
        return settings

    p1 = str(raw.get("person1_name") or settings["person1_name"]).strip()
    p2 = str(raw.get("person2_name") or settings["person2_name"]).strip()
    settings["person1_name"] = p1 or "Jimmy"
    if not p2 or p2.casefold() == "sambo":
        settings["person2_name"] = "Viktoria"
    else:
        settings["person2_name"] = p2
    settings["person1_share"] = person1_share_percent(raw)

    categories: list[str] = []
    seen: set[str] = set()
    source = raw.get("categories")
    if not isinstance(source, list) or not source:
        source = DEFAULT_CATEGORIES
    for item in list(DEFAULT_CATEGORIES) + list(source):
        name = str(item).strip()
        key = name.casefold()
        if name and key not in seen:
            categories.append(name)
            seen.add(key)
    settings["categories"] = categories
    return settings


def resolve_person_key(value: Any, settings: dict[str, Any] | None = None) -> str:
    raw = str(value or "").strip()
    if raw in VALID_PAYERS:
        return raw
    folded = raw.casefold()
    settings = settings or default_settings()
    person1_names = {str(settings.get("person1_name") or "Jimmy").casefold(), "jimmy"}
    person2_names = {
        str(settings.get("person2_name") or "Viktoria").casefold(),
        "sambo",
        "viktoria",
    }
    if folded in person1_names:
        return "person1"
    if folded in person2_names:
        return "person2"
    return "person1"


def resolve_split(value: Any, settings: dict[str, Any] | None = None) -> str:
    raw = str(value or "").strip()
    if raw in VALID_SPLITS:
        return raw
    if not raw:
        return SPLIT_DEFAULT
    settings = settings or default_settings()
    folded = raw.casefold()
    if folded in {"sambo", "viktoria", str(settings.get("person2_name") or "").casefold()}:
        return SPLIT_PERSON2
    if folded in {"jimmy", str(settings.get("person1_name") or "").casefold()}:
        return SPLIT_PERSON1
    if folded in {"lika", "equal", "50/50"}:
        return SPLIT_EQUAL
    return SPLIT_DEFAULT


def _parse_amount(value: Any, *, allow_empty: bool = False) -> float | None:
    if value is None or value == "":
        return None if allow_empty else None
    try:
        amount = round(float(value), 2)
    except (TypeError, ValueError):
        return None
    if amount < 0:
        return None
    return amount


def normalize_template(raw: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    kind = raw.get("kind") if raw.get("kind") in VALID_BILL_KINDS else BILL_FIXED
    default_amount = _parse_amount(raw.get("default_amount"), allow_empty=True)
    if kind == BILL_VARIABLE:
        default_amount = None
    try:
        sort_order = int(raw.get("sort_order") or 0)
    except (TypeError, ValueError):
        sort_order = 0
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "name": name,
        "category": str(raw.get("category") or "Övrigt").strip() or "Övrigt",
        "kind": kind,
        "paid_by": resolve_person_key(raw.get("paid_by"), settings),
        "default_amount": default_amount,
        "sort_order": sort_order,
    }


def normalize_bill(raw: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    try:
        year = int(raw.get("year"))
        month = int(raw.get("month"))
    except (TypeError, ValueError):
        return None
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        return None
    name = str(raw.get("name") or raw.get("description") or "").strip()
    if not name:
        return None
    kind = raw.get("kind") if raw.get("kind") in VALID_BILL_KINDS else BILL_FIXED
    amount = _parse_amount(raw.get("amount"), allow_empty=True)
    legacy_split = raw.get("legacy_split")
    if legacy_split not in VALID_SPLITS:
        legacy_split = None
    now = utc_now_iso()
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "template_id": str(raw.get("template_id") or "") or None,
        "year": year,
        "month": month,
        "name": name,
        "category": str(raw.get("category") or "Övrigt").strip() or "Övrigt",
        "kind": kind,
        "paid_by": resolve_person_key(raw.get("paid_by"), settings),
        "amount": amount,
        "paid": bool(raw.get("paid")),
        "legacy_split": legacy_split,
        "created_at": str(raw.get("created_at") or now),
        "updated_at": str(raw.get("updated_at") or raw.get("created_at") or now),
    }


def normalize_purchase(raw: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    amount = _parse_amount(raw.get("amount"))
    if amount is None or amount <= 0:
        return None
    raw_date = str(raw.get("date") or "")[:10]
    try:
        parsed = date.fromisoformat(raw_date)
        iso_date = parsed.isoformat()
    except ValueError:
        iso_date = date.today().isoformat()
    now = utc_now_iso()
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "date": iso_date,
        "description": str(raw.get("description") or "").strip() or "Köp",
        "amount": amount,
        "paid_by": resolve_person_key(raw.get("paid_by"), settings),
        "split": resolve_split(raw.get("split"), settings),
        "created_at": str(raw.get("created_at") or now),
        "updated_at": str(raw.get("updated_at") or raw.get("created_at") or now),
    }


def normalize_settlement_payment(raw: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    amount = _parse_amount(raw.get("amount"))
    if amount is None or amount <= 0:
        return None
    from_person = resolve_person_key(raw.get("from_person"), settings)
    to_person = resolve_person_key(raw.get("to_person"), settings)
    if from_person == to_person:
        return None
    raw_date = str(raw.get("date") or "")[:10]
    try:
        iso_date = date.fromisoformat(raw_date).isoformat()
    except ValueError:
        iso_date = date.today().isoformat()
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "date": iso_date,
        "from_person": from_person,
        "to_person": to_person,
        "amount": amount,
        "note": str(raw.get("note") or "Gör upp").strip() or "Gör upp",
        "created_at": str(raw.get("created_at") or utc_now_iso()),
    }


def _legacy_expense(raw: dict[str, Any], settings: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    try:
        year = int(raw.get("year"))
        month = int(raw.get("month"))
        amount = round(float(raw.get("amount")), 2)
    except (TypeError, ValueError):
        return None
    if month < 1 or month > 12 or amount < 0:
        return None
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "year": year,
        "month": month,
        "category": str(raw.get("category") or "Övrigt").strip() or "Övrigt",
        "amount": amount,
        "paid_by": resolve_person_key(raw.get("paid_by"), settings),
        "split": resolve_split(raw.get("split"), settings),
        "description": str(raw.get("description") or "").strip(),
        "paid": bool(raw.get("paid")),
        "fixed": bool(raw.get("fixed")),
        "created_at": str(raw.get("created_at") or utc_now_iso()),
    }


def _template_key(name: str, category: str, paid_by: str, kind: str) -> tuple[str, str, str, str]:
    return (name.strip().casefold(), category.strip().casefold(), paid_by, kind)


def migrate_legacy_expenses(data: dict[str, Any]) -> dict[str, Any]:
    """Flytta gamla månadsutgifter till räkningar och delade köp utan att tappa belopp eller fördelning."""
    settings = data["settings"]
    templates = list(data.get("bill_templates") or [])
    bills = list(data.get("bills") or [])
    purchases = list(data.get("purchases") or [])
    existing_template_keys = {
        _template_key(item["name"], item["category"], item["paid_by"], item["kind"]) for item in templates
    }
    existing_bill_keys = {
        (item.get("year"), item.get("month"), item.get("template_id"), item.get("name"), item.get("amount"))
        for item in bills
    }
    existing_purchase_ids = {item.get("id") for item in purchases}
    existing_bill_ids = {item.get("id") for item in bills}

    for expense in data.get("legacy_expenses") or []:
        name = expense.get("description") or expense.get("category") or "Utgift"
        if expense.get("fixed"):
            kind = BILL_FIXED
            key = _template_key(name, expense["category"], expense["paid_by"], kind)
            template = next(
                (
                    item
                    for item in templates
                    if _template_key(item["name"], item["category"], item["paid_by"], item["kind"]) == key
                ),
                None,
            )
            if template is None:
                template = {
                    "id": str(uuid.uuid4()),
                    "name": name,
                    "category": expense["category"],
                    "kind": kind,
                    "paid_by": expense["paid_by"],
                    "default_amount": expense["amount"],
                    "sort_order": len(templates),
                }
                templates.append(template)
                existing_template_keys.add(key)
            bill_id = expense["id"]
            bill_key = (expense["year"], expense["month"], template["id"], name, expense["amount"])
            if bill_id not in existing_bill_ids and bill_key not in existing_bill_keys:
                legacy_split = expense["split"] if expense["split"] != SPLIT_DEFAULT else None
                bills.append(
                    {
                        "id": bill_id,
                        "template_id": template["id"],
                        "year": expense["year"],
                        "month": expense["month"],
                        "name": name,
                        "category": expense["category"],
                        "kind": kind,
                        "paid_by": expense["paid_by"],
                        "amount": expense["amount"],
                        "paid": expense["paid"],
                        "legacy_split": legacy_split,
                        "created_at": expense["created_at"],
                        "updated_at": expense["created_at"],
                    }
                )
                existing_bill_ids.add(bill_id)
        else:
            if expense["id"] in existing_purchase_ids:
                continue
            if expense["amount"] <= 0:
                continue
            purchases.append(
                {
                    "id": expense["id"],
                    "date": f"{expense['year']:04d}-{expense['month']:02d}-01",
                    "description": name,
                    "amount": expense["amount"],
                    "paid_by": expense["paid_by"],
                    "split": expense["split"],
                    "created_at": expense["created_at"],
                    "updated_at": expense["created_at"],
                }
            )
            existing_purchase_ids.add(expense["id"])

    data["bill_templates"] = templates
    data["bills"] = bills
    data["purchases"] = purchases
    return data


def normalize_data(raw: Any) -> dict[str, Any]:
    data = empty_data()
    if not isinstance(raw, dict):
        return data

    data["settings"] = normalize_settings(raw.get("settings"))
    settings = data["settings"]

    templates = []
    for item in raw.get("bill_templates") or []:
        template = normalize_template(item, settings)
        if template:
            templates.append(template)
            if template["category"] not in settings["categories"]:
                settings["categories"].append(template["category"])
    templates.sort(key=lambda item: (item.get("sort_order", 0), item.get("name") or ""))
    data["bill_templates"] = templates

    bills = []
    for item in raw.get("bills") or []:
        bill = normalize_bill(item, settings)
        if bill:
            bills.append(bill)
    data["bills"] = bills

    purchases = []
    for item in raw.get("purchases") or []:
        purchase = normalize_purchase(item, settings)
        if purchase:
            purchases.append(purchase)
    data["purchases"] = purchases

    settlements = []
    for item in raw.get("settlements") or []:
        payment = normalize_settlement_payment(item, settings)
        if payment:
            settlements.append(payment)
    data["settlements"] = settlements

    legacy = []
    for item in raw.get("legacy_expenses") or raw.get("expenses") or []:
        expense = _legacy_expense(item, settings)
        if expense:
            legacy.append(expense)
    data["legacy_expenses"] = legacy

    version = raw.get("version") or 1
    try:
        version = int(version)
    except (TypeError, ValueError):
        version = 1
    if version < DATA_VERSION or (legacy and not raw.get("bills") and not raw.get("purchases")):
        data = migrate_legacy_expenses(data)

    data["version"] = DATA_VERSION
    data["settings"] = settings
    return data


def new_template(
    *,
    name: str,
    category: str,
    kind: str,
    paid_by: str,
    default_amount: float | None,
    sort_order: int,
) -> dict[str, Any]:
    template = normalize_template(
        {
            "id": str(uuid.uuid4()),
            "name": name,
            "category": category,
            "kind": kind,
            "paid_by": paid_by,
            "default_amount": default_amount,
            "sort_order": sort_order,
        },
        default_settings(),
    )
    if template is None:
        raise ValueError("Ogiltig återkommande post")
    return template


def bills_for_month(bills: list[dict[str, Any]], year: int, month: int) -> list[dict[str, Any]]:
    rows = [bill for bill in bills if bill.get("year") == year and bill.get("month") == month]
    rows.sort(key=lambda bill: (bill.get("kind") != BILL_FIXED, bill.get("name") or ""))
    return rows


def set_bill_paid(data: dict[str, Any], bill_id: str, paid: bool | None = None) -> dict[str, Any]:
    """Ändra betald-status på en räkning. paid=None växlar status."""
    updated = copy.deepcopy(data)
    for bill in updated.get("bills") or []:
        if bill.get("id") == bill_id:
            bill["paid"] = (not bool(bill.get("paid"))) if paid is None else bool(paid)
            bill["updated_at"] = utc_now_iso()
            break
    return updated


def set_bill_amount(data: dict[str, Any], bill_id: str, amount: float) -> dict[str, Any]:
    updated = copy.deepcopy(data)
    for bill in updated.get("bills") or []:
        if bill.get("id") == bill_id:
            bill["amount"] = round(float(amount), 2)
            bill["updated_at"] = utc_now_iso()
            break
    return updated


def mark_month_bills_paid(
    data: dict[str, Any],
    year: int,
    month: int,
    paid: bool,
    paid_by: str | None = None,
) -> dict[str, Any]:
    """Sätt betald-status på månadens räkningar i en enda ändring."""
    updated = copy.deepcopy(data)
    now = utc_now_iso()
    for bill in updated.get("bills") or []:
        if bill.get("year") != year or bill.get("month") != month:
            continue
        if paid_by and bill.get("paid_by") != paid_by:
            continue
        bill["paid"] = bool(paid)
        bill["updated_at"] = now
    return updated


def bill_has_amount(bill: dict[str, Any]) -> bool:
    amount = bill.get("amount")
    return amount is not None and amount != ""


def missing_amount_bills(bills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [bill for bill in bills if not bill_has_amount(bill)]


def create_month_from_templates(
    data: dict[str, Any], year: int, month: int
) -> tuple[dict[str, Any], int, int]:
    """Skapa månadens räkningar från mallen. Hoppar över poster som redan finns."""
    updated = copy.deepcopy(data)
    existing_template_ids = {
        bill.get("template_id")
        for bill in updated.get("bills") or []
        if bill.get("year") == year and bill.get("month") == month and bill.get("template_id")
    }
    added = 0
    skipped = 0
    now = utc_now_iso()
    for template in sorted(updated.get("bill_templates") or [], key=lambda item: item.get("sort_order", 0)):
        if template["id"] in existing_template_ids:
            skipped += 1
            continue
        amount = template.get("default_amount") if template.get("kind") == BILL_FIXED else None
        updated["bills"].append(
            {
                "id": str(uuid.uuid4()),
                "template_id": template["id"],
                "year": year,
                "month": month,
                "name": template["name"],
                "category": template["category"],
                "kind": template["kind"],
                "paid_by": template["paid_by"],
                "amount": amount,
                "paid": False,
                "legacy_split": None,
                "created_at": now,
                "updated_at": now,
            }
        )
        added += 1
    return updated, added, skipped


def bill_split(bill: dict[str, Any]) -> str:
    legacy = bill.get("legacy_split")
    if legacy in VALID_SPLITS:
        return legacy
    return SPLIT_DEFAULT


def bill_settlement(
    bills: list[dict[str, Any]],
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Räkna månadens avräkning på alla räkningar som har ett belopp.

    Varje person ansvarar för sina egna räkningar. Betald-status är en checklista
    och styr inte swish-beloppet.
    """
    missing = missing_amount_bills(bills)
    counted = [bill for bill in bills if bill_has_amount(bill)]
    total = round(sum(float(bill["amount"]) for bill in counted), 2)
    paid = {"person1": 0.0, "person2": 0.0}
    share = {"person1": 0.0, "person2": 0.0}
    for bill in counted:
        amount = float(bill["amount"])
        payer = bill.get("paid_by") if bill.get("paid_by") in VALID_PAYERS else "person1"
        paid[payer] = round(paid[payer] + amount, 2)
        share1, share2 = split_shares(amount, bill_split(bill), settings)
        share["person1"] = round(share["person1"] + share1, 2)
        share["person2"] = round(share["person2"] + share2, 2)

    net = round(paid["person1"] - share["person1"], 2)
    preliminary = bool(missing)
    if abs(net) < 0.005:
        direction = "even"
        amount = 0.0
        summary = "Ni är kvitt."
    elif net > 0:
        direction = "person2_pays_person1"
        amount = net
        summary = f"{person_name(settings, 'person2')} swishar {person_name(settings, 'person1')} {format_sek(amount)}"
    else:
        direction = "person1_pays_person2"
        amount = abs(net)
        summary = f"{person_name(settings, 'person1')} swishar {person_name(settings, 'person2')} {format_sek(amount)}"

    if preliminary:
        summary = f"Preliminärt: {summary}" if direction != "even" else "Preliminärt: Ni är kvitt så här långt."

    paid_count = sum(1 for bill in bills if bill.get("paid"))
    return {
        "total": total,
        "person1_paid": paid["person1"],
        "person2_paid": paid["person2"],
        "person1_share": share["person1"],
        "person2_share": share["person2"],
        "net": net,
        "amount": amount,
        "direction": direction,
        "summary": summary,
        "preliminary": preliminary,
        "missing_count": len(missing),
        "bill_count": len(bills),
        "paid_count": paid_count,
        "unpaid_count": len(bills) - paid_count,
    }


def purchase_balance(
    purchases: list[dict[str, Any]],
    settlements: list[dict[str, Any]],
    settings: dict[str, Any],
) -> dict[str, Any]:
    """Löpande saldo för delade köp. Positivt person1-saldo betyder att person2 är skyldig."""
    balance1 = 0.0
    for purchase in purchases:
        amount = float(purchase.get("amount") or 0)
        share1, _share2 = split_shares(amount, purchase.get("split") or SPLIT_DEFAULT, settings)
        if purchase.get("paid_by") == "person1":
            balance1 = round(balance1 + (amount - share1), 2)
        else:
            balance1 = round(balance1 - share1, 2)

    for payment in settlements:
        amount = float(payment.get("amount") or 0)
        if payment.get("from_person") == "person2" and payment.get("to_person") == "person1":
            balance1 = round(balance1 - amount, 2)
        elif payment.get("from_person") == "person1" and payment.get("to_person") == "person2":
            balance1 = round(balance1 + amount, 2)

    p1 = person_name(settings, "person1")
    p2 = person_name(settings, "person2")
    if abs(balance1) < 0.005:
        summary = "Ni är kvitt på delade köp."
        direction = "even"
        amount = 0.0
        from_person = None
        to_person = None
    elif balance1 > 0:
        summary = f"{p2} är skyldig {p1} {format_sek(balance1)}"
        direction = "person2_pays_person1"
        amount = balance1
        from_person = "person2"
        to_person = "person1"
    else:
        summary = f"{p1} är skyldig {p2} {format_sek(abs(balance1))}"
        direction = "person1_pays_person2"
        amount = abs(balance1)
        from_person = "person1"
        to_person = "person2"

    return {
        "person1_balance": balance1,
        "amount": amount,
        "direction": direction,
        "summary": summary,
        "from_person": from_person,
        "to_person": to_person,
    }


def settle_up(
    data: dict[str, Any],
    *,
    on_date: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    updated = copy.deepcopy(data)
    balance = purchase_balance(updated.get("purchases") or [], updated.get("settlements") or [], updated["settings"])
    if balance["direction"] == "even":
        return updated, None
    payment = {
        "id": str(uuid.uuid4()),
        "date": on_date or date.today().isoformat(),
        "from_person": balance["from_person"],
        "to_person": balance["to_person"],
        "amount": balance["amount"],
        "note": "Gör upp",
        "created_at": utc_now_iso(),
    }
    updated.setdefault("settlements", []).append(payment)
    return updated, payment


def move_template(data: dict[str, Any], template_id: str, direction: int) -> dict[str, Any]:
    updated = copy.deepcopy(data)
    templates = sorted(updated.get("bill_templates") or [], key=lambda item: item.get("sort_order", 0))
    index = next((i for i, item in enumerate(templates) if item.get("id") == template_id), None)
    if index is None:
        return updated
    target = index + direction
    if target < 0 or target >= len(templates):
        return updated
    templates[index], templates[target] = templates[target], templates[index]
    for order, item in enumerate(templates):
        item["sort_order"] = order
    updated["bill_templates"] = templates
    return updated


def available_bill_periods(bills: list[dict[str, Any]]) -> list[tuple[int, int]]:
    periods = {(int(bill["year"]), int(bill["month"])) for bill in bills if bill.get("year") and bill.get("month")}
    return sorted(periods)


def monthly_bill_trend(bills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[int, int], float] = {}
    for bill in bills:
        if not bill_has_amount(bill):
            continue
        key = (int(bill["year"]), int(bill["month"]))
        buckets[key] = round(buckets.get(key, 0.0) + float(bill["amount"]), 2)
    rows = []
    for year, month in sorted(buckets):
        rows.append(
            {
                "year": year,
                "month": month,
                "label": month_label(year, month),
                "total": buckets[(year, month)],
            }
        )
    return rows


def category_breakdown_from_bills(bills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, float] = {}
    for bill in bills:
        if not bill_has_amount(bill):
            continue
        category = bill.get("category") or "Övrigt"
        totals[category] = round(totals.get(category, 0.0) + float(bill["amount"]), 2)
    rows = [{"category": name, "amount": amount} for name, amount in totals.items()]
    rows.sort(key=lambda row: (-row["amount"], row["category"]))
    return rows


def export_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    settings = data["settings"]
    rows: list[dict[str, Any]] = []
    for bill in sorted(data.get("bills") or [], key=lambda item: (item.get("year"), item.get("month"), item.get("name"))):
        rows.append(
            {
                "Typ": "Räkning",
                "Datum": f"{bill.get('year')}-{int(bill.get('month')):02d}",
                "Namn": bill.get("name"),
                "Kategori": bill.get("category"),
                "Fast/rörlig": "Fast" if bill.get("kind") == BILL_FIXED else "Rörlig",
                "Belopp": "" if not bill_has_amount(bill) else bill.get("amount"),
                "Betalad av": person_name(settings, bill.get("paid_by")),
                "Betald": "Ja" if bill.get("paid") else "Nej",
                "Fördelning": split_label(bill_split(bill), settings),
            }
        )
    for purchase in sorted(data.get("purchases") or [], key=lambda item: item.get("date") or "", reverse=True):
        rows.append(
            {
                "Typ": "Delat köp",
                "Datum": purchase.get("date"),
                "Namn": purchase.get("description"),
                "Kategori": "",
                "Fast/rörlig": "",
                "Belopp": purchase.get("amount"),
                "Betalad av": person_name(settings, purchase.get("paid_by")),
                "Betald": "",
                "Fördelning": split_label(purchase.get("split") or SPLIT_DEFAULT, settings),
            }
        )
    for payment in data.get("settlements") or []:
        rows.append(
            {
                "Typ": "Uppgörelse",
                "Datum": payment.get("date"),
                "Namn": payment.get("note"),
                "Kategori": "",
                "Fast/rörlig": "",
                "Belopp": payment.get("amount"),
                "Betalad av": person_name(settings, payment.get("from_person")),
                "Betald": "",
                "Fördelning": f"Till {person_name(settings, payment.get('to_person'))}",
            }
        )
    return rows


def add_category(settings: dict[str, Any], name: str) -> dict[str, Any]:
    updated = normalize_settings(settings)
    category = name.strip()
    if not category:
        raise ValueError("Kategorinamnet får inte vara tomt.")
    existing = {item.casefold() for item in updated["categories"]}
    if category.casefold() in existing:
        raise ValueError("Kategorin finns redan.")
    updated["categories"].append(category)
    return updated
