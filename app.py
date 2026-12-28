"""Utgiftskollen – gemensam månadsbudget för Bogfors Ekonomi."""

from __future__ import annotations

from datetime import date
from io import StringIO

import altair as alt
import pandas as pd
import streamlit as st

from logic import (
    MONTH_NAMES,
    SPLIT_DEFAULT,
    SPLIT_PERSON1,
    SPLIT_PERSON2,
    add_category,
    available_years,
    category_breakdown,
    copy_fixed_expenses,
    expenses_for_month,
    expenses_to_csv_rows,
    filter_expenses,
    format_sek,
    month_label,
    month_totals,
    monthly_trend,
    new_expense,
    normalize_data,
    person_breakdown,
    person_name,
    previous_month,
    settlement,
    split_label,
)
from storage import StorageError, load_data, persistence_status, save_data

st.set_page_config(
    page_title="Utgiftskollen · Bogfors Ekonomi",
    page_icon="🏠",
    layout="centered",
    initial_sidebar_state="auto",
)

CACHE_TTL_SECONDS = 8

CUSTOM_CSS = """
<style>
    .block-container { padding-top: 1.2rem; padding-bottom: 3rem; max-width: 760px; }
    h1, h2, h3 { letter-spacing: -0.02em; }
    .app-kicker {
        color: #1F7A6B;
        font-weight: 700;
        font-size: 0.85rem;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        margin-bottom: 0.15rem;
    }
    .kpi-grid {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 0.7rem;
        margin: 0.4rem 0 1.1rem 0;
    }
    .kpi-card {
        background: #ffffff;
        border: 1px solid #e4ddd2;
        border-radius: 16px;
        padding: 0.9rem 1rem;
        box-shadow: 0 1px 2px rgba(28, 40, 51, 0.04);
    }
    .kpi-label { color: #5d6d7e; font-size: 0.82rem; margin-bottom: 0.2rem; }
    .kpi-value { font-size: 1.25rem; font-weight: 700; color: #1C2833; }
    .kpi-card.accent { background: #e8f4f1; border-color: #b7d9d1; }
    .settle-box {
        background: #1F7A6B;
        color: white;
        border-radius: 18px;
        padding: 1.1rem 1.2rem;
        margin: 0.6rem 0 1.1rem 0;
    }
    .settle-box h3 { color: white; margin: 0 0 0.35rem 0; }
    .settle-box p { margin: 0; font-size: 1.05rem; }
    .expense-card {
        background: #ffffff;
        border: 1px solid #e4ddd2;
        border-radius: 16px;
        padding: 0.85rem 1rem 0.4rem 1rem;
        margin-bottom: 0.7rem;
    }
    .status-paid { color: #1F7A6B; font-weight: 700; }
    .status-unpaid { color: #B45309; font-weight: 700; }
    .muted { color: #5d6d7e; font-size: 0.9rem; }
    div[data-testid="stMetricValue"] { font-size: 1.3rem; }
    .stButton button { min-height: 2.7rem; border-radius: 12px; }
    @media (max-width: 640px) {
        .kpi-grid { grid-template-columns: 1fr 1fr; }
        .kpi-value { font-size: 1.1rem; }
        .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
    }
</style>
"""


def inject_css() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def kpi_html(label: str, value: str, accent: bool = False) -> str:
    klass = "kpi-card accent" if accent else "kpi-card"
    return (
        f'<div class="{klass}"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div></div>'
    )


def render_kpis(items: list[tuple[str, str, bool]]) -> None:
    cards = "".join(kpi_html(label, value, accent) for label, value, accent in items)
    st.markdown(f'<div class="kpi-grid">{cards}</div>', unsafe_allow_html=True)


def current_period() -> tuple[int, int]:
    today = date.today()
    return today.year, today.month


def ensure_state() -> None:
    year, month = current_period()
    st.session_state.setdefault("year", year)
    st.session_state.setdefault("month", month)
    st.session_state.setdefault("page", "Översikt")
    st.session_state.setdefault("data_cache", None)
    st.session_state.setdefault("data_loaded_at", 0.0)
    st.session_state.setdefault("flash", None)


def load_app_data(*, force: bool = False) -> dict:
    import time

    now = time.time()
    cached = st.session_state.get("data_cache")
    loaded_at = float(st.session_state.get("data_loaded_at") or 0)
    if not force and cached is not None and (now - loaded_at) < CACHE_TTL_SECONDS:
        return cached
    data = normalize_data(load_data())
    st.session_state["data_cache"] = data
    st.session_state["data_loaded_at"] = now
    return data


def persist(data: dict, message: str) -> dict:
    saved = save_data(data, message=message)
    st.session_state["data_cache"] = saved
    import time

    st.session_state["data_loaded_at"] = time.time()
    return saved


def flash(message: str, kind: str = "success") -> None:
    st.session_state["flash"] = {"message": message, "kind": kind}


def show_flash() -> None:
    item = st.session_state.get("flash")
    if not item:
        return
    kind = item.get("kind")
    message = item.get("message")
    if kind == "error":
        st.error(message)
    elif kind == "warning":
        st.warning(message)
    else:
        st.success(message)
    st.session_state["flash"] = None


def year_options(data: dict) -> list[int]:
    years = set(available_years(data.get("expenses") or []))
    today_year = date.today().year
    years.update({today_year - 1, today_year, today_year + 1, int(st.session_state["year"])})
    return sorted(years)


def period_selector(data: dict) -> tuple[int, int]:
    years = year_options(data)
    current_year = int(st.session_state["year"])
    current_month = int(st.session_state["month"])
    year_index = years.index(current_year) if current_year in years else years.index(date.today().year)
    month_index = current_month - 1
    col_year, col_month = st.columns(2)
    with col_year:
        year = st.selectbox("År", years, index=year_index, key="period_year")
    with col_month:
        month = st.selectbox(
            "Månad",
            list(range(1, 13)),
            index=month_index,
            format_func=lambda m: MONTH_NAMES[m - 1].capitalize(),
            key="period_month",
        )
    st.session_state["year"] = int(year)
    st.session_state["month"] = int(month)
    return int(year), int(month)


def split_options(settings: dict) -> list[tuple[str, str]]:
    return [
        (SPLIT_DEFAULT, split_label(SPLIT_DEFAULT, settings)),
        (SPLIT_PERSON1, split_label(SPLIT_PERSON1, settings)),
        (SPLIT_PERSON2, split_label(SPLIT_PERSON2, settings)),
    ]


SWEDISH_AXIS = alt.Axis(labelExpr="replace(datum.label, ',', ' ')")


def category_chart(rows: list[dict]) -> None:
    if not rows:
        st.info("Inga utgifter att visa ännu.")
        return
    df = pd.DataFrame(rows)
    df["etikett"] = df["amount"].map(format_sek)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=6, color="#1F7A6B")
        .encode(
            x=alt.X("amount:Q", title="Belopp (kr)", axis=SWEDISH_AXIS),
            y=alt.Y("category:N", sort="-x", title=""),
            tooltip=[
                alt.Tooltip("category:N", title="Kategori"),
                alt.Tooltip("etikett:N", title="Belopp"),
            ],
        )
        .properties(height=max(180, 36 * len(df)))
    )
    st.altair_chart(chart, width="stretch")


def trend_chart(rows: list[dict]) -> None:
    if not rows:
        st.info("Det finns ingen historik att rita upp ännu.")
        return
    df = pd.DataFrame(rows)
    df["totalt_etikett"] = df["total"].map(format_sek)
    df["betalt_etikett"] = df["paid"].map(format_sek)
    df["obetalt_etikett"] = df["unpaid"].map(format_sek)
    chart = (
        alt.Chart(df)
        .mark_line(point=True, color="#1F7A6B", strokeWidth=3)
        .encode(
            x=alt.X("label:N", title="", sort=list(df["label"])),
            y=alt.Y("total:Q", title="Totalt (kr)", axis=SWEDISH_AXIS),
            tooltip=[
                alt.Tooltip("label:N", title="Månad"),
                alt.Tooltip("totalt_etikett:N", title="Totalt"),
                alt.Tooltip("betalt_etikett:N", title="Betalt"),
                alt.Tooltip("obetalt_etikett:N", title="Obetalt"),
            ],
        )
        .properties(height=280)
    )
    st.altair_chart(chart, width="stretch")


def render_sidebar(data: dict) -> str:
    status = persistence_status()
    with st.sidebar:
        st.markdown("### Utgiftskollen")
        st.caption("Bogfors Ekonomi")
        if status["active"]:
            st.success(status["label"])
        else:
            st.warning(status["label"])
        st.caption(status["detail"])
        st.divider()
        pages = [
            "Översikt",
            "Lägg till utgift",
            "Utgifter",
            "Avräkning",
            "Totalt",
            "Inställningar",
        ]
        page = st.radio("Meny", pages, index=pages.index(st.session_state.get("page", "Översikt")))
        st.session_state["page"] = page
        st.divider()
        if st.button("Uppdatera data", width="stretch"):
            try:
                load_app_data(force=True)
                flash("Datan är uppdaterad.")
            except StorageError as exc:
                flash(str(exc), "error")
            st.rerun()
        settings = data["settings"]
        st.caption(
            f"{person_name(settings, 'person1')} · {person_name(settings, 'person2')}"
        )
    return page


def page_overview(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="app-kicker">Månadsöversikt</div>', unsafe_allow_html=True)
    st.title("Utgiftskollen")
    year, month = period_selector(data)
    st.subheader(month_label(year, month).capitalize())

    month_expenses = expenses_for_month(data["expenses"], year, month)
    totals = month_totals(month_expenses)
    settle = settlement(month_expenses, settings, paid_only=True)

    render_kpis(
        [
            ("Totalt", format_sek(totals["total"]), False),
            ("Betalt", format_sek(totals["paid"]), False),
            ("Obetalt", format_sek(totals["unpaid"]), False),
            ("Avräkning", format_sek(settle["amount"]) if settle["amount"] else "Jämnt", True),
        ]
    )
    st.markdown(
        f'<div class="settle-box"><h3>Vem ska betala vad</h3><p>{settle["summary"]}</p></div>',
        unsafe_allow_html=True,
    )
    if totals["unpaid"]:
        st.caption(
            "Avräkningen räknas på utgifter som är markerade som betalda. "
            f"Obetalda poster på {format_sek(totals['unpaid'])} ingår inte ännu."
        )

    prev_year, prev_month = previous_month(year, month)
    if st.button(
        f"Kopiera fasta utgifter från {month_label(prev_year, prev_month)}",
        width="stretch",
    ):
        try:
            updated, copied = copy_fixed_expenses(
                data, target_year=year, target_month=month
            )
            if copied:
                persist(updated, f"Kopiera fasta utgifter till {month_label(year, month)}")
                if copied == 1:
                    flash("1 fast utgift kopierades och är nu obetald.")
                else:
                    flash(f"{copied} fasta utgifter kopierades och är nu obetalda.")
            else:
                flash(
                    "Inga nya fasta utgifter att kopiera. Antingen saknas de i förra månaden, "
                    "eller så finns de redan här.",
                    "warning",
                )
        except StorageError as exc:
            flash(str(exc), "error")
        st.rerun()

    st.markdown("### Per kategori")
    breakdown = category_breakdown(month_expenses)
    category_chart(breakdown)
    if breakdown:
        table = pd.DataFrame(
            {
                "Kategori": [row["category"] for row in breakdown],
                "Belopp": [format_sek(row["amount"]) for row in breakdown],
            }
        )
        st.dataframe(table, hide_index=True, width="stretch")

    st.markdown("### Per person")
    people = person_breakdown(month_expenses, settings)
    p1 = person_name(settings, "person1")
    p2 = person_name(settings, "person2")
    person_table = pd.DataFrame(
        [
            {
                "Person": p1,
                "Har lagt ut": format_sek(people["person1"]["paid"]),
                "Andel av månaden": format_sek(people["person1"]["share"]),
            },
            {
                "Person": p2,
                "Har lagt ut": format_sek(people["person2"]["paid"]),
                "Andel av månaden": format_sek(people["person2"]["share"]),
            },
        ]
    )
    st.dataframe(person_table, hide_index=True, width="stretch")
    st.caption("Tabellen ovan visar alla utgifter i månaden, både betalda och obetalda.")


def page_add(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="app-kicker">Ny post</div>', unsafe_allow_html=True)
    st.title("Lägg till utgift")
    year, month = period_selector(data)

    categories = list(settings["categories"])
    split_choices = split_options(settings)
    split_labels = {key: label for key, label in split_choices}

    with st.form("add_expense", clear_on_submit=True):
        category = st.selectbox("Kategori", categories)
        custom_category = st.text_input(
            "Egen kategori (valfritt)",
            placeholder="Lämna tomt för att använda kategorin ovan",
        )
        amount = st.number_input("Belopp (kr)", min_value=0.0, step=1.0, format="%.2f")
        paid_by = st.radio(
            "Vem som betalar",
            ["person1", "person2"],
            format_func=lambda key: person_name(settings, key),
            horizontal=True,
        )
        split = st.radio(
            "Fördelning",
            [key for key, _label in split_choices],
            format_func=lambda key: split_labels[key],
        )
        description = st.text_input("Beskrivning", placeholder="Till exempel hyra, ICA eller SL")
        paid = st.checkbox("Betald", value=False)
        fixed = st.checkbox("Fast utgift (kan kopieras till nästa månad)", value=False)
        submitted = st.form_submit_button("Spara utgift", width="stretch")

    if submitted:
        chosen_category = custom_category.strip() or category
        if amount <= 0:
            st.error("Ange ett belopp som är större än 0 kr.")
            return
        try:
            if chosen_category not in settings["categories"]:
                settings = add_category(settings, chosen_category)
                data["settings"] = settings
            expense = new_expense(
                year=year,
                month=month,
                category=chosen_category,
                amount=float(amount),
                paid_by=paid_by,
                split=split,
                description=description,
                paid=paid,
                fixed=fixed,
            )
            data["expenses"].append(expense)
            persist(data, f"Lägg till utgift: {chosen_category}")
            flash(f"Utgiften på {format_sek(amount)} sparades.")
            st.rerun()
        except (StorageError, ValueError) as exc:
            st.error(str(exc))


def _expense_index(data: dict, expense_id: str) -> int | None:
    for index, expense in enumerate(data["expenses"]):
        if expense.get("id") == expense_id:
            return index
    return None


def page_expenses(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="app-kicker">Hantera poster</div>', unsafe_allow_html=True)
    st.title("Utgifter")
    year, month = period_selector(data)
    month_expenses = expenses_for_month(data["expenses"], year, month)

    status = st.selectbox(
        "Status",
        ["alla", "obetalda", "betalda"],
        format_func=lambda value: {"alla": "Alla", "obetalda": "Obetalda", "betalda": "Betalda"}[value],
    )
    categories = ["alla"] + list(settings["categories"])
    category = st.selectbox(
        "Kategori",
        categories,
        format_func=lambda value: "Alla kategorier" if value == "alla" else value,
    )
    person = st.selectbox(
        "Person",
        ["alla", "person1", "person2"],
        format_func=lambda value: "Båda" if value == "alla" else person_name(settings, value),
    )

    visible = filter_expenses(month_expenses, status=status, category=category, person=person)
    count = len(visible)
    noun = "utgift" if count == 1 else "utgifter"
    st.caption(f"{count} {noun} visas för {month_label(year, month)}.")

    if not visible:
        st.info("Inga utgifter matchar filtren.")
        return

    for expense in visible:
        status_text = "Betald" if expense["paid"] else "Obetald"
        status_class = "status-paid" if expense["paid"] else "status-unpaid"
        title = expense["description"] or expense["category"]
        st.markdown(
            f"""
            <div class="expense-card">
              <div class="{status_class}">{status_text}</div>
              <strong>{title}</strong>
              <div class="muted">{expense["category"]} · {format_sek(expense["amount"])}</div>
              <div class="muted">{person_name(settings, expense["paid_by"])} betalade · {split_label(expense["split"], settings)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        toggle_label = "Markera som obetald" if expense["paid"] else "Markera som betald"
        if st.button(toggle_label, key=f"toggle-{expense['id']}", width="stretch"):
            index = _expense_index(data, expense["id"])
            if index is not None:
                try:
                    data["expenses"][index]["paid"] = not data["expenses"][index]["paid"]
                    persist(data, "Ändra betalstatus")
                    flash("Betalstatus uppdaterades.")
                except StorageError as exc:
                    flash(str(exc), "error")
                st.rerun()

        with st.expander("Redigera eller ta bort"):
            with st.form(f"edit-{expense['id']}"):
                new_category = st.selectbox(
                    "Kategori",
                    settings["categories"]
                    if expense["category"] in settings["categories"]
                    else settings["categories"] + [expense["category"]],
                    index=(
                        settings["categories"].index(expense["category"])
                        if expense["category"] in settings["categories"]
                        else len(settings["categories"])
                    ),
                    key=f"cat-{expense['id']}",
                )
                new_amount = st.number_input(
                    "Belopp (kr)",
                    min_value=0.0,
                    value=float(expense["amount"]),
                    step=1.0,
                    format="%.2f",
                    key=f"amt-{expense['id']}",
                )
                new_paid_by = st.radio(
                    "Vem som betalar",
                    ["person1", "person2"],
                    index=0 if expense["paid_by"] == "person1" else 1,
                    format_func=lambda key: person_name(settings, key),
                    horizontal=True,
                    key=f"payer-{expense['id']}",
                )
                split_keys = [SPLIT_DEFAULT, SPLIT_PERSON1, SPLIT_PERSON2]
                new_split = st.radio(
                    "Fördelning",
                    split_keys,
                    index=split_keys.index(expense["split"]) if expense["split"] in split_keys else 0,
                    format_func=lambda key: split_label(key, settings),
                    key=f"split-{expense['id']}",
                )
                new_description = st.text_input(
                    "Beskrivning",
                    value=expense["description"],
                    key=f"desc-{expense['id']}",
                )
                new_paid = st.checkbox("Betald", value=bool(expense["paid"]), key=f"paid-{expense['id']}")
                new_fixed = st.checkbox(
                    "Fast utgift",
                    value=bool(expense["fixed"]),
                    key=f"fixed-{expense['id']}",
                )
                save_edit = st.form_submit_button("Spara ändringar", width="stretch")
            if save_edit:
                if new_amount <= 0:
                    st.error("Ange ett belopp som är större än 0 kr.")
                else:
                    index = _expense_index(data, expense["id"])
                    if index is not None:
                        try:
                            data["expenses"][index].update(
                                {
                                    "category": new_category,
                                    "amount": round(float(new_amount), 2),
                                    "paid_by": new_paid_by,
                                    "split": new_split,
                                    "description": new_description.strip(),
                                    "paid": bool(new_paid),
                                    "fixed": bool(new_fixed),
                                }
                            )
                            persist(data, "Redigera utgift")
                            flash("Utgiften uppdaterades.")
                            st.rerun()
                        except StorageError as exc:
                            st.error(str(exc))
            confirm = st.checkbox("Jag vill ta bort den här utgiften", key=f"confirm-{expense['id']}")
            if st.button(
                "Ta bort utgift",
                key=f"delete-{expense['id']}",
                width="stretch",
                disabled=not confirm,
            ):
                try:
                    data["expenses"] = [e for e in data["expenses"] if e.get("id") != expense["id"]]
                    persist(data, "Ta bort utgift")
                    flash("Utgiften togs bort.")
                    st.rerun()
                except StorageError as exc:
                    st.error(str(exc))


def page_settlement(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="app-kicker">Swish mellan er</div>', unsafe_allow_html=True)
    st.title("Vem ska betala vad")
    year, month = period_selector(data)
    month_expenses = expenses_for_month(data["expenses"], year, month)
    settle = settlement(month_expenses, settings, paid_only=True)
    p1 = person_name(settings, "person1")
    p2 = person_name(settings, "person2")

    st.subheader(month_label(year, month).capitalize())
    st.markdown(
        f'<div class="settle-box"><h3>Att swisha</h3><p>{settle["summary"]}</p></div>',
        unsafe_allow_html=True,
    )

    render_kpis(
        [
            ("Totalt i månaden", format_sek(settle["total"]), False),
            ("Betalt underlag", format_sek(settle["settled_total"]), False),
            (f"{p1} har lagt ut", format_sek(settle["person1_paid"]), False),
            (f"{p2} har lagt ut", format_sek(settle["person2_paid"]), False),
        ]
    )

    share_table = pd.DataFrame(
        [
            {
                "Person": p1,
                "Har lagt ut": format_sek(settle["person1_paid"]),
                "Ska stå för": format_sek(settle["person1_share"]),
                "Skillnad": format_sek(round(settle["person1_paid"] - settle["person1_share"], 2)),
            },
            {
                "Person": p2,
                "Har lagt ut": format_sek(settle["person2_paid"]),
                "Ska stå för": format_sek(settle["person2_share"]),
                "Skillnad": format_sek(round(settle["person2_paid"] - settle["person2_share"], 2)),
            },
        ]
    )
    st.dataframe(share_table, hide_index=True, width="stretch")
    st.caption(
        "Positiv skillnad betyder att personen har lagt ut mer än sin andel. "
        "Avräkningen gäller utgifter som är markerade som betalda."
    )
    if settle["unpaid_total"]:
        st.info(
            f"Det finns obetalda utgifter på {format_sek(settle['unpaid_total'])}. "
            "Markera dem som betalda när de är lagda, så kommer de med i avräkningen."
        )

    include_unpaid = st.checkbox("Visa även en avräkning som tar med obetalda utgifter")
    if include_unpaid:
        preview = settlement(month_expenses, settings, paid_only=False)
        st.write(preview["summary"])


def page_totals(data: dict) -> None:
    settings = data["settings"]
    expenses = data["expenses"]
    st.markdown('<div class="app-kicker">Historik</div>', unsafe_allow_html=True)
    st.title("Totalt över tid")

    years = available_years(expenses)
    year_choice = st.selectbox(
        "År",
        ["Alla år"] + [str(year) for year in years],
    )
    if year_choice == "Alla år":
        selected = list(expenses)
        scope_label = "alla månader"
    else:
        selected = [e for e in expenses if e.get("year") == int(year_choice)]
        scope_label = year_choice

    totals = month_totals(selected)
    settle = settlement(selected, settings, paid_only=True)
    render_kpis(
        [
            ("Totalt", format_sek(totals["total"]), False),
            ("Betalt", format_sek(totals["paid"]), False),
            ("Obetalt", format_sek(totals["unpaid"]), False),
            ("Poster", str(len(selected)), True),
        ]
    )
    st.caption(f"Sammanställning för {scope_label}. {settle['summary']}")

    st.markdown("### Månadsutveckling")
    trend_chart(monthly_trend(selected))

    st.markdown("### Kategorier")
    breakdown = category_breakdown(selected)
    category_chart(breakdown)
    if breakdown:
        table = pd.DataFrame(
            {
                "Kategori": [row["category"] for row in breakdown],
                "Belopp": [format_sek(row["amount"]) for row in breakdown],
            }
        )
        st.dataframe(table, hide_index=True, width="stretch")

    st.markdown("### Per person")
    people = person_breakdown(selected, settings)
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Person": person_name(settings, "person1"),
                    "Har lagt ut": format_sek(people["person1"]["paid"]),
                    "Andel": format_sek(people["person1"]["share"]),
                },
                {
                    "Person": person_name(settings, "person2"),
                    "Har lagt ut": format_sek(people["person2"]["paid"]),
                    "Andel": format_sek(people["person2"]["share"]),
                },
            ]
        ),
        hide_index=True,
        width="stretch",
    )

    st.markdown("### Exportera")
    rows = expenses_to_csv_rows(selected, settings)
    csv_buffer = StringIO()
    pd.DataFrame(rows).to_csv(csv_buffer, index=False, sep=";")
    csv_bytes = csv_buffer.getvalue().encode("utf-8-sig")
    st.download_button(
        "Ladda ner CSV",
        data=csv_bytes,
        file_name="bogfors-ekonomi-utgifter.csv",
        mime="text/csv",
        width="stretch",
        disabled=not rows,
    )


def page_settings(data: dict) -> None:
    settings = data["settings"]
    status = persistence_status()
    st.markdown('<div class="app-kicker">Anpassa appen</div>', unsafe_allow_html=True)
    st.title("Inställningar")

    if status["active"]:
        st.success(f"{status['label']}. {status['detail']}")
    else:
        st.warning(f"{status['label']}. {status['detail']}")

    with st.form("settings_form"):
        person1 = st.text_input("Namn på person 1", value=settings["person1_name"])
        person2 = st.text_input("Namn på person 2", value=settings["person2_name"])
        share1 = st.slider(
            f"Standardandel för {settings['person1_name']} (%)",
            min_value=0,
            max_value=100,
            value=int(round(float(settings["person1_share"]))),
            help="Resten läggs på den andra personen. Använd till exempel inkomstfördelning.",
        )
        st.caption(f"Då blir standardfördelningen {share1}/{100 - share1}.")
        saved = st.form_submit_button("Spara inställningar", width="stretch")
    if saved:
        name1 = person1.strip()
        name2 = person2.strip()
        if not name1 or not name2:
            st.error("Båda namnen behöver fyllas i.")
        elif name1.casefold() == name2.casefold():
            st.error("Välj två olika namn så att det syns vem som har betalat.")
        else:
            try:
                data["settings"]["person1_name"] = name1
                data["settings"]["person2_name"] = name2
                data["settings"]["person1_share"] = float(share1)
                persist(data, "Uppdatera inställningar")
                flash("Inställningarna sparades.")
                st.rerun()
            except StorageError as exc:
                st.error(str(exc))

    st.markdown("### Kategorier")
    st.write(", ".join(settings["categories"]))
    with st.form("add_category"):
        new_cat = st.text_input("Ny kategori")
        add_clicked = st.form_submit_button("Lägg till kategori", width="stretch")
    if add_clicked:
        try:
            data["settings"] = add_category(settings, new_cat)
            persist(data, f"Lägg till kategori: {new_cat.strip()}")
            flash("Kategorin lades till.")
            st.rerun()
        except (StorageError, ValueError) as exc:
            st.error(str(exc))

    st.markdown("### Så här sparas datan")
    st.write(
        "När `GITHUB_TOKEN` och `GITHUB_REPO` finns i appens secrets sparas "
        "`data/expenses.json` direkt till GitHub. Annars används den lokala filen, "
        "vilket räcker för utveckling men inte för Streamlit Community Cloud."
    )


def main() -> None:
    inject_css()
    ensure_state()
    show_flash()
    try:
        data = load_app_data()
    except StorageError as exc:
        st.error(str(exc))
        st.stop()
        return

    page = render_sidebar(data)
    pages = {
        "Översikt": page_overview,
        "Lägg till utgift": page_add,
        "Utgifter": page_expenses,
        "Avräkning": page_settlement,
        "Totalt": page_totals,
        "Inställningar": page_settings,
    }
    pages.get(page, page_overview)(data)


if __name__ == "__main__":
    main()
else:
    # Streamlit kör filen som modul, så gränssnittet ska starta även då.
    main()
