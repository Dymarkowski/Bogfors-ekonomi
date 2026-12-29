"""Beräkningslogik för Utgiftskollen / Dyfors Ekonomi."""

from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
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
SPLIT_PERSON1 = "person1"
SPLIT_PERSON2 = "person2"
VALID_SPLITS = {SPLIT_DEFAULT, SPLIT_PERSON1, SPLIT_PERSON2}
VALID_PAYERS = {"person1", "person2"}

DATA_VERSION = 1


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
        "expenses": [],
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


def person_name(settings: dict[str, Any], person_key: str) -> str:
    if person_key == "person1":
        return str(settings.get("person1_name") or "Jimmy")
    if person_key == "person2":
        return str(settings.get("person2_name") or "Viktoria")
    return person_key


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
    if split == SPLIT_PERSON1:
        return f"100 % {p1}"
    if split == SPLIT_PERSON2:
        return f"100 % {p2}"
    return f"Standard ({share1:.0f}/{share2:.0f})"


def expense_shares(expense: dict[str, Any], settings: dict[str, Any]) -> tuple[float, float]:
    """Returnera (person1_andel, person2_andel) för en utgift."""
    amount = round(float(expense.get("amount") or 0.0), 2)
    split = expense.get("split") or SPLIT_DEFAULT
    if split == SPLIT_PERSON1:
        return amount, 0.0
    if split == SPLIT_PERSON2:
        return 0.0, amount

    share1_pct = person1_share_percent(settings)
    share1 = round(amount * share1_pct / 100.0, 2)
    share2 = round(amount - share1, 2)
    return share1, share2


def normalize_settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    settings = default_settings()
    if not isinstance(raw, dict):
        return settings

    p1 = str(raw.get("person1_name") or settings["person1_name"]).strip()
    p2 = str(raw.get("person2_name") or settings["person2_name"]).strip()
    settings["person1_name"] = p1 or "Jimmy"
    # Äldre standardnamn utan egen namnändring ska visas som Viktoria.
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
    """Koppla betalare till stabilt id. Namn som Sambo/Viktoria pekar på person 2."""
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
    known_person2 = {
        "sambo",
        "viktoria",
        str(settings.get("person2_name") or "").casefold(),
    }
    known_person1 = {"jimmy", str(settings.get("person1_name") or "").casefold()}
    if folded in known_person2:
        return SPLIT_PERSON2
    if folded in known_person1:
        return SPLIT_PERSON1
    return SPLIT_DEFAULT


def normalize_expense(
    raw: dict[str, Any], settings: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    try:
        year = int(raw.get("year"))
        month = int(raw.get("month"))
        amount = round(float(raw.get("amount")), 2)
    except (TypeError, ValueError):
        return None
    if month < 1 or month > 12 or year < 2000 or year > 2100:
        return None
    if amount < 0:
        return None

    paid_by = resolve_person_key(raw.get("paid_by"), settings)
    split = resolve_split(raw.get("split"), settings)
    category = str(raw.get("category") or "Övrigt").strip() or "Övrigt"
    description = str(raw.get("description") or "").strip()
    expense_id = str(raw.get("id") or uuid.uuid4())
    created_at = str(raw.get("created_at") or utc_now_iso())
    updated_at = str(raw.get("updated_at") or created_at)

    return {
        "id": expense_id,
        "year": year,
        "month": month,
        "category": category,
        "amount": amount,
        "paid_by": paid_by,
        "split": split,
        "description": description,
        "paid": bool(raw.get("paid")),
        "fixed": bool(raw.get("fixed")),
        "created_at": created_at,
        "updated_at": updated_at,
    }


def normalize_data(raw: Any) -> dict[str, Any]:
    data = empty_data()
    if not isinstance(raw, dict):
        return data
    data["settings"] = normalize_settings(raw.get("settings"))
    expenses: list[dict[str, Any]] = []
    for item in raw.get("expenses") or []:
        expense = normalize_expense(item, data["settings"])
        if expense:
            expenses.append(expense)
            category = expense["category"]
            if category not in data["settings"]["categories"]:
                data["settings"]["categories"].append(category)
    data["expenses"] = expenses
    data["version"] = DATA_VERSION
    return data


def new_expense(
    *,
    year: int,
    month: int,
    category: str,
    amount: float,
    paid_by: str,
    split: str,
    description: str,
    paid: bool,
    fixed: bool,
) -> dict[str, Any]:
    now = utc_now_iso()
    expense = normalize_expense(
        {
            "id": str(uuid.uuid4()),
            "year": year,
            "month": month,
            "category": category,
            "amount": amount,
            "paid_by": paid_by,
            "split": split,
            "description": description,
            "paid": paid,
            "fixed": fixed,
            "created_at": now,
            "updated_at": now,
        }
    )
    if expense is None:
        raise ValueError("Ogiltig utgift")
    return expense


def expenses_for_month(
    expenses: list[dict[str, Any]], year: int, month: int
) -> list[dict[str, Any]]:
    return [e for e in expenses if e.get("year") == year and e.get("month") == month]


def filter_expenses(
    expenses: list[dict[str, Any]],
    *,
    status: str = "alla",
    category: str | None = None,
    person: str | None = None,
) -> list[dict[str, Any]]:
    result = list(expenses)
    if status == "obetalda":
        result = [e for e in result if not e.get("paid")]
    elif status == "betalda":
        result = [e for e in result if e.get("paid")]
    if category and category != "alla":
        result = [e for e in result if e.get("category") == category]
    if person and person != "alla":
        result = [e for e in result if e.get("paid_by") == person]
    result.sort(key=lambda e: (not e.get("paid"), e.get("category") or "", e.get("description") or ""))
    return result


def month_totals(expenses: list[dict[str, Any]]) -> dict[str, float]:
    total = round(sum(float(e.get("amount") or 0) for e in expenses), 2)
    paid = round(sum(float(e.get("amount") or 0) for e in expenses if e.get("paid")), 2)
    unpaid = round(total - paid, 2)
    return {"total": total, "paid": paid, "unpaid": unpaid}


def category_breakdown(expenses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, float] = {}
    for expense in expenses:
        category = expense.get("category") or "Övrigt"
        totals[category] = round(totals.get(category, 0.0) + float(expense.get("amount") or 0), 2)
    rows = [{"category": name, "amount": amount} for name, amount in totals.items()]
    rows.sort(key=lambda row: (-row["amount"], row["category"]))
    return rows


def person_breakdown(
    expenses: list[dict[str, Any]], settings: dict[str, Any]
) -> dict[str, dict[str, float]]:
    paid = {"person1": 0.0, "person2": 0.0}
    share = {"person1": 0.0, "person2": 0.0}
    for expense in expenses:
        amount = float(expense.get("amount") or 0)
        payer = expense.get("paid_by") if expense.get("paid_by") in VALID_PAYERS else "person1"
        paid[payer] = round(paid[payer] + amount, 2)
        s1, s2 = expense_shares(expense, settings)
        share["person1"] = round(share["person1"] + s1, 2)
        share["person2"] = round(share["person2"] + s2, 2)
    return {
        "person1": {"paid": paid["person1"], "share": share["person1"]},
        "person2": {"paid": paid["person2"], "share": share["person2"]},
    }


def settlement(
    expenses: list[dict[str, Any]],
    settings: dict[str, Any],
    *,
    paid_only: bool = True,
) -> dict[str, Any]:
    """Räkna ut vem som ska swisha vem.

    Avräkningen baseras som standard på utgifter som är markerade som betalda,
    eftersom obetalda räkningar ännu inte har lagts ut av någon.
    """
    relevant = [e for e in expenses if e.get("paid")] if paid_only else list(expenses)
    breakdown = person_breakdown(relevant, settings)
    p1_paid = breakdown["person1"]["paid"]
    p2_paid = breakdown["person2"]["paid"]
    p1_share = breakdown["person1"]["share"]
    p2_share = breakdown["person2"]["share"]
    # Positivt netto: person1 har lagt ut mer än sin andel och ska få pengar.
    net = round(p1_paid - p1_share, 2)
    totals = month_totals(expenses)

    if abs(net) < 0.005:
        direction = "even"
        from_person = None
        to_person = None
        amount = 0.0
        summary = "Ni ligger jämnt. Ingen behöver swisha den andra."
    elif net > 0:
        direction = "person2_pays_person1"
        from_person = "person2"
        to_person = "person1"
        amount = net
        summary = (
            f"{person_name(settings, 'person2')} ska swisha "
            f"{person_name(settings, 'person1')} {format_sek(amount)}."
        )
    else:
        direction = "person1_pays_person2"
        from_person = "person1"
        to_person = "person2"
        amount = abs(net)
        summary = (
            f"{person_name(settings, 'person1')} ska swisha "
            f"{person_name(settings, 'person2')} {format_sek(amount)}."
        )

    return {
        "total": totals["total"],
        "paid_total": totals["paid"],
        "unpaid_total": totals["unpaid"],
        "settled_total": round(p1_paid + p2_paid, 2),
        "person1_paid": p1_paid,
        "person2_paid": p2_paid,
        "person1_share": p1_share,
        "person2_share": p2_share,
        "net": net,
        "amount": amount,
        "direction": direction,
        "from_person": from_person,
        "to_person": to_person,
        "summary": summary,
        "paid_only": paid_only,
        "expense_count": len(relevant),
    }


def _fixed_fingerprint(expense: dict[str, Any]) -> tuple:
    return (
        expense.get("category"),
        round(float(expense.get("amount") or 0), 2),
        (expense.get("description") or "").strip().casefold(),
        expense.get("paid_by"),
        expense.get("split"),
        bool(expense.get("fixed")),
    )


def previous_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def copy_fixed_expenses(
    data: dict[str, Any],
    *,
    target_year: int,
    target_month: int,
    source_year: int | None = None,
    source_month: int | None = None,
) -> tuple[dict[str, Any], int]:
    """Kopiera fasta utgifter till en ny månad och nollställ till obetald.

    Hoppar över poster som redan finns i målmånaden (samma kategori, belopp,
    beskrivning, betalare och fördelning).
    """
    updated = copy.deepcopy(data)
    if source_year is None or source_month is None:
        source_year, source_month = previous_month(target_year, target_month)

    source = [
        e
        for e in updated.get("expenses", [])
        if e.get("year") == source_year and e.get("month") == source_month and e.get("fixed")
    ]
    existing = {
        _fixed_fingerprint(e)
        for e in updated.get("expenses", [])
        if e.get("year") == target_year and e.get("month") == target_month
    }

    copied = 0
    now = utc_now_iso()
    for expense in source:
        fingerprint = _fixed_fingerprint(expense)
        if fingerprint in existing:
            continue
        clone = copy.deepcopy(expense)
        clone["id"] = str(uuid.uuid4())
        clone["year"] = target_year
        clone["month"] = target_month
        clone["paid"] = False
        clone["created_at"] = now
        clone["updated_at"] = now
        updated["expenses"].append(clone)
        existing.add(fingerprint)
        copied += 1
    return updated, copied


def available_periods(expenses: list[dict[str, Any]]) -> list[tuple[int, int]]:
    periods = {(int(e["year"]), int(e["month"])) for e in expenses if e.get("year") and e.get("month")}
    return sorted(periods)


def available_years(expenses: list[dict[str, Any]]) -> list[int]:
    years = sorted({int(e["year"]) for e in expenses if e.get("year")})
    return years


def monthly_trend(expenses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[tuple[int, int], dict[str, float]] = {}
    for expense in expenses:
        key = (int(expense["year"]), int(expense["month"]))
        bucket = buckets.setdefault(key, {"total": 0.0, "paid": 0.0, "unpaid": 0.0})
        amount = float(expense.get("amount") or 0)
        bucket["total"] = round(bucket["total"] + amount, 2)
        if expense.get("paid"):
            bucket["paid"] = round(bucket["paid"] + amount, 2)
        else:
            bucket["unpaid"] = round(bucket["unpaid"] + amount, 2)
    rows = []
    for year, month in sorted(buckets):
        bucket = buckets[(year, month)]
        rows.append(
            {
                "year": year,
                "month": month,
                "period": f"{year}-{month:02d}",
                "label": month_label(year, month),
                "total": bucket["total"],
                "paid": bucket["paid"],
                "unpaid": bucket["unpaid"],
            }
        )
    return rows


def add_category(settings: dict[str, Any], name: str) -> dict[str, Any]:
    updated = normalize_settings(settings)
    category = name.strip()
    if not category:
        raise ValueError("Kategorinamnet får inte vara tomt.")
    existing = {c.casefold() for c in updated["categories"]}
    if category.casefold() in existing:
        raise ValueError("Kategorin finns redan.")
    updated["categories"].append(category)
    return updated


def expenses_to_csv_rows(
    expenses: list[dict[str, Any]], settings: dict[str, Any]
) -> list[dict[str, Any]]:
    rows = []
    for expense in sorted(
        expenses, key=lambda e: (e.get("year"), e.get("month"), e.get("category"), e.get("description"))
    ):
        s1, s2 = expense_shares(expense, settings)
        rows.append(
            {
                "År": expense.get("year"),
                "Månad": expense.get("month"),
                "Månadsnamn": MONTH_NAMES[int(expense.get("month")) - 1],
                "Kategori": expense.get("category"),
                "Beskrivning": expense.get("description"),
                "Belopp": expense.get("amount"),
                "Betalad av": person_name(settings, expense.get("paid_by")),
                "Fördelning": split_label(expense.get("split") or SPLIT_DEFAULT, settings),
                f"Andel {person_name(settings, 'person1')}": s1,
                f"Andel {person_name(settings, 'person2')}": s2,
                "Betald": "Ja" if expense.get("paid") else "Nej",
                "Fast utgift": "Ja" if expense.get("fixed") else "Nej",
            }
        )
    return rows
