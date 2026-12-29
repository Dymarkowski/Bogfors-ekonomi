"""Utgiftskollen – gemensam månadsbudget för Bogfors Ekonomi."""

from __future__ import annotations

import html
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
from auth import (
    load_auth_config,
    local_password_opt_out,
    lockout_remaining,
    password_is_configured,
    passwords_match,
    register_failure,
)
from storage import StorageError, load_data, persistence_status, save_data
from styles import inject_styles

st.set_page_config(
    page_title="Utgiftskollen · Bogfors Ekonomi",
    page_icon="◆",
    layout="centered",
    initial_sidebar_state="collapsed",
)

CACHE_TTL_SECONDS = 8
NAV_PRIMARY = ["Hem", "Utgifter", "Avräkning", "Mer"]
NAV_MORE = ["Totalt", "Inställningar", "Lägg till"]

CATEGORY_TONES = {
    "Boende & Hyra": "#E2B07A",
    "Mat & Dagligvaror": "#7DDBC3",
    "El & Bredband": "#8FB4D9",
    "Transport & Bil": "#C9B48A",
    "Försäkringar": "#B7A6D9",
    "Prenumerationer": "#D7A0B0",
    "Nöje & Restaurang": "#E0A36A",
    "Hem & Inredning": "#9FCBB0",
    "Övrigt": "#A8B0B8",
}

SWEDISH_AXIS = alt.Axis(
    labelExpr="replace(datum.label, ',', ' ')",
    labelColor="#9AA3AD",
    titleColor="#9AA3AD",
    gridColor="rgba(255,255,255,0.06)",
    domainColor="rgba(255,255,255,0.08)",
    tickColor="rgba(255,255,255,0.08)",
    labelFont="Manrope",
    titleFont="Manrope",
)


def current_period() -> tuple[int, int]:
    today = date.today()
    return today.year, today.month


def ensure_state() -> None:
    year, month = current_period()
    st.session_state.setdefault("year", year)
    st.session_state.setdefault("month", month)
    st.session_state.setdefault("page", "Hem")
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


def category_tone(category: str) -> str:
    return CATEGORY_TONES.get(category, "#A8B0B8")


def category_mark(category: str) -> str:
    parts = [part for part in category.replace("&", " ").split() if part]
    if not parts:
        return "Öv"
    if len(parts) == 1:
        return parts[0][:2].capitalize()
    return (parts[0][0] + parts[1][0]).upper()


def style_chart(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure(background="#171B22")
        .configure_view(strokeWidth=0, fill="#171B22")
        .configure_axis(
            labelColor="#9AA3AD",
            titleColor="#9AA3AD",
            gridColor="rgba(255,255,255,0.06)",
            domainColor="rgba(255,255,255,0.08)",
            tickColor="rgba(255,255,255,0.08)",
            labelFont="Manrope",
            titleFont="Manrope",
        )
        .configure_legend(labelColor="#F4F1EA", titleColor="#9AA3AD")
    )


def category_chart(rows: list[dict]) -> None:
    if not rows:
        st.markdown('<div class="empty-card">Inga utgifter att visa ännu.</div>', unsafe_allow_html=True)
        return
    df = pd.DataFrame(rows)
    df["etikett"] = df["amount"].map(format_sek)
    df["ton"] = df["category"].map(category_tone)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=7, height=16)
        .encode(
            x=alt.X("amount:Q", title="Belopp (kr)", axis=SWEDISH_AXIS),
            y=alt.Y(
                "category:N",
                sort="-x",
                title="",
                axis=alt.Axis(labelLimit=240, labelColor="#C5CDD6", labelFont="Manrope"),
            ),
            color=alt.Color("ton:N", scale=None, legend=None),
            tooltip=[
                alt.Tooltip("category:N", title="Kategori"),
                alt.Tooltip("etikett:N", title="Belopp"),
            ],
        )
        .properties(height=max(180, 38 * len(df)))
    )
    st.altair_chart(style_chart(chart), width="stretch")


def trend_chart(rows: list[dict]) -> None:
    if not rows:
        st.markdown(
            '<div class="empty-card">Det finns ingen historik att rita upp ännu.</div>',
            unsafe_allow_html=True,
        )
        return
    df = pd.DataFrame(rows)
    df["totalt_etikett"] = df["total"].map(format_sek)
    df["betalt_etikett"] = df["paid"].map(format_sek)
    df["obetalt_etikett"] = df["unpaid"].map(format_sek)
    chart = (
        alt.Chart(df)
        .mark_line(point=alt.OverlayMarkDef(filled=True, size=70), color="#E2B07A", strokeWidth=3)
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
    st.altair_chart(style_chart(chart), width="stretch")


def render_header(data: dict) -> None:
    status = persistence_status()
    chip_class = "status-chip live" if status["active"] else "status-chip"
    settings = data["settings"]
    people = f"{person_name(settings, 'person1')} · {person_name(settings, 'person2')}"
    st.markdown(
        f"""
        <div class="app-top">
          <div>
            <p class="brand-kicker">Bogfors Ekonomi</p>
            <p class="brand-title">Utgiftskollen</p>
            <p class="brand-sub">{html.escape(people)}</p>
          </div>
          <div class="{chip_class}"><span class="dot"></span>{html.escape(status["label"])}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_nav() -> str:
    current = st.session_state.get("page", "Hem")
    primary_default = current if current in NAV_PRIMARY else "Mer"
    selected = st.pills(
        "Meny",
        NAV_PRIMARY,
        default=primary_default,
        label_visibility="collapsed",
        key="main_nav",
    )
    choice = selected or primary_default
    if choice == "Mer":
        more_default = current if current in NAV_MORE else "Totalt"
        more = st.pills(
            "Mer",
            NAV_MORE,
            default=more_default,
            label_visibility="collapsed",
            key="more_nav",
        )
        page = more or more_default
    else:
        page = choice
    st.session_state["page"] = page
    return page


def render_kpis(items: list[tuple[str, str, bool]]) -> None:
    cards = []
    for label, value, accent in items:
        klass = "kpi-card accent" if accent else "kpi-card"
        cards.append(
            f'<div class="{klass}"><div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value">{html.escape(value)}</div></div>'
        )
    st.markdown(f'<div class="kpi-grid">{"".join(cards)}</div>', unsafe_allow_html=True)


def render_hero(settle: dict) -> None:
    if settle["direction"] == "even":
        amount = "Jämnt"
        copy = settle["summary"]
    else:
        amount = format_sek(settle["amount"])
        copy = settle["summary"]
    st.markdown(
        f"""
        <div class="hero-card">
          <div class="hero-kicker">Att swisha</div>
          <div class="hero-amount">{html.escape(amount)}</div>
          <div class="hero-copy">{html.escape(copy)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_category_rows(rows: list[dict]) -> None:
    if not rows:
        return
    peak = max(row["amount"] for row in rows) or 1
    blocks = []
    for row in rows:
        width = max(6, round(row["amount"] / peak * 100))
        blocks.append(
            f"""
            <div class="cat-row">
              <div style="flex:1">
                <div class="cat-name">{html.escape(row["category"])}</div>
                <div class="bar-track"><div class="bar-fill" style="width:{width}%; background:{category_tone(row["category"])}"></div></div>
              </div>
              <div class="cat-amount">{html.escape(format_sek(row["amount"]))}</div>
            </div>
            """
        )
    st.markdown("".join(blocks), unsafe_allow_html=True)


def render_person_cards(people: dict, settings: dict) -> None:
    blocks = []
    for key in ("person1", "person2"):
        name = person_name(settings, key)
        paid = format_sek(people[key]["paid"])
        share = format_sek(people[key]["share"])
        blocks.append(
            f"""
            <div class="person-card">
              <div>
                <div class="person-name">{html.escape(name)}</div>
                <div class="person-meta">Andel {html.escape(share)}</div>
              </div>
              <div class="person-amount">{html.escape(paid)}</div>
            </div>
            """
        )
    st.markdown("".join(blocks), unsafe_allow_html=True)


def save_new_expense(
    data: dict,
    *,
    year: int,
    month: int,
    category: str,
    custom_category: str,
    amount: float,
    paid_by: str,
    split: str,
    description: str,
    paid: bool,
    fixed: bool,
) -> bool:
    settings = data["settings"]
    chosen_category = custom_category.strip() or category
    if amount <= 0:
        st.error("Ange ett belopp som är större än 0 kr.")
        return False
    try:
        if chosen_category not in settings["categories"]:
            data["settings"] = add_category(settings, chosen_category)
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
        return True
    except (StorageError, ValueError) as exc:
        st.error(str(exc))
        return False


def render_quick_add(data: dict, year: int, month: int) -> None:
    settings = data["settings"]
    st.markdown(
        """
        <div class="quick-title">Snabbregistrering</div>
        <div class="quick-help">Belopp, kategori och vem som betalade. Resten kan vänta.</div>
        """,
        unsafe_allow_html=True,
    )
    with st.form("quick_add", clear_on_submit=True):
        amount = st.number_input("Belopp (kr)", min_value=0.0, step=1.0, format="%.2f", key="quick_amount")
        category = st.selectbox("Kategori", settings["categories"], key="quick_category")
        paid_by = st.radio(
            "Vem som betalar",
            ["person1", "person2"],
            format_func=lambda key: person_name(settings, key),
            horizontal=True,
            key="quick_payer",
        )
        with st.expander("Fler detaljer"):
            description = st.text_input("Beskrivning", placeholder="Till exempel hyra, ICA eller SL")
            split = st.radio(
                "Fördelning",
                [SPLIT_DEFAULT, SPLIT_PERSON1, SPLIT_PERSON2],
                format_func=lambda key: split_label(key, settings),
                key="quick_split",
            )
            custom_category = st.text_input("Egen kategori (valfritt)")
            paid = st.checkbox("Betald", value=False, key="quick_paid")
            fixed = st.checkbox("Fast utgift", value=False, key="quick_fixed")
        submitted = st.form_submit_button("Spara utgift", width="stretch", type="primary")

    if submitted and save_new_expense(
        data,
        year=year,
        month=month,
        category=category,
        custom_category=custom_category,
        amount=float(amount),
        paid_by=paid_by,
        split=split,
        description=description,
        paid=paid,
        fixed=fixed,
    ):
        st.rerun()


def page_home(data: dict) -> None:
    settings = data["settings"]
    year = int(st.session_state["year"])
    month = int(st.session_state["month"])

    render_quick_add(data, year, month)
    year, month = period_selector(data)
    month_expenses = expenses_for_month(data["expenses"], year, month)
    totals = month_totals(month_expenses)
    settle = settlement(month_expenses, settings, paid_only=True)
    st.markdown(
        f'<div class="section-label">{html.escape(month_label(year, month).capitalize())}</div>',
        unsafe_allow_html=True,
    )
    render_hero(settle)
    render_kpis(
        [
            ("Totalt", format_sek(totals["total"]), False),
            ("Betalt", format_sek(totals["paid"]), False),
            ("Obetalt", format_sek(totals["unpaid"]), True),
            ("Poster", str(len(month_expenses)), False),
        ]
    )
    if totals["unpaid"]:
        st.caption(
            "Avräkningen räknas på utgifter som är markerade som betalda. "
            f"Obetalda poster på {format_sek(totals['unpaid'])} ingår inte ännu."
        )

    unpaid = [e for e in month_expenses if not e.get("paid")]
    if unpaid:
        st.markdown('<div class="section-label">Väntar på betalning</div>', unsafe_allow_html=True)
        render_expense_rows(data, unpaid[:4], compact=True)

    prev_year, prev_month = previous_month(year, month)
    if st.button(
        f"Kopiera fasta utgifter från {month_label(prev_year, prev_month)}",
        width="stretch",
    ):
        try:
            updated, copied = copy_fixed_expenses(data, target_year=year, target_month=month)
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

    st.markdown('<div class="section-label">Per kategori</div>', unsafe_allow_html=True)
    breakdown = category_breakdown(month_expenses)
    category_chart(breakdown)
    render_category_rows(breakdown)

    st.markdown('<div class="section-label">Per person</div>', unsafe_allow_html=True)
    render_person_cards(person_breakdown(month_expenses, settings), settings)
    st.caption("Personkorten visar alla utgifter i månaden, både betalda och obetalda.")


def page_add(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="section-label">Fullständigt formulär</div>', unsafe_allow_html=True)
    year, month = period_selector(data)
    split_choices = split_options(settings)
    split_labels = {key: label for key, label in split_choices}

    with st.form("add_expense", clear_on_submit=True):
        category = st.selectbox("Kategori", settings["categories"])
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
        submitted = st.form_submit_button("Spara utgift", width="stretch", type="primary")

    if submitted and save_new_expense(
        data,
        year=year,
        month=month,
        category=category,
        custom_category=custom_category,
        amount=float(amount),
        paid_by=paid_by,
        split=split,
        description=description,
        paid=paid,
        fixed=fixed,
    ):
        st.rerun()


def _expense_index(data: dict, expense_id: str) -> int | None:
    for index, expense in enumerate(data["expenses"]):
        if expense.get("id") == expense_id:
            return index
    return None


def render_expense_rows(data: dict, expenses: list[dict], *, compact: bool = False) -> None:
    settings = data["settings"]
    for expense in expenses:
        status_text = "Betald" if expense["paid"] else "Obetald"
        status_class = "paid" if expense["paid"] else "unpaid"
        title = expense["description"] or expense["category"]
        st.markdown(
            f"""
            <div class="tx-row">
              <div class="tx-chip" style="background:{category_tone(expense["category"])}">{html.escape(category_mark(expense["category"]))}</div>
              <div>
                <div class="tx-title">{html.escape(title)}</div>
                <div class="tx-meta">{html.escape(expense["category"])} · {html.escape(person_name(settings, expense["paid_by"]))} · {html.escape(split_label(expense["split"], settings))}</div>
              </div>
              <div>
                <div class="tx-amount">{html.escape(format_sek(expense["amount"]))}</div>
                <span class="tx-status {status_class}">{status_text}</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        toggle_label = "Markera som obetald" if expense["paid"] else "Markera som betald"
        if st.button(toggle_label, key=f"toggle-{expense['id']}-{'c' if compact else 'f'}", width="stretch"):
            index = _expense_index(data, expense["id"])
            if index is not None:
                try:
                    data["expenses"][index]["paid"] = not data["expenses"][index]["paid"]
                    persist(data, "Ändra betalstatus")
                    flash("Betalstatus uppdaterades.")
                except StorageError as exc:
                    flash(str(exc), "error")
                st.rerun()

        if compact:
            continue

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
                save_edit = st.form_submit_button("Spara ändringar", width="stretch", type="primary")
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


def page_expenses(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="section-label">Utgifter</div>', unsafe_allow_html=True)
    year, month = period_selector(data)
    month_expenses = expenses_for_month(data["expenses"], year, month)

    status_label = st.pills(
        "Status",
        ["Alla", "Obetalda", "Betalda"],
        default="Alla",
        key="expense_status",
    )
    status = {"Alla": "alla", "Obetalda": "obetalda", "Betalda": "betalda"}.get(status_label or "Alla", "alla")
    filter_col1, filter_col2 = st.columns(2)
    categories = ["alla"] + list(settings["categories"])
    with filter_col1:
        category = st.selectbox(
            "Kategori",
            categories,
            format_func=lambda value: "Alla kategorier" if value == "alla" else value,
        )
    with filter_col2:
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
        st.markdown('<div class="empty-card">Inga utgifter matchar filtren.</div>', unsafe_allow_html=True)
        return

    render_expense_rows(data, visible, compact=False)


def page_settlement(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="section-label">Vem ska betala vad</div>', unsafe_allow_html=True)
    year, month = period_selector(data)
    month_expenses = expenses_for_month(data["expenses"], year, month)
    settle = settlement(month_expenses, settings, paid_only=True)
    p1 = person_name(settings, "person1")
    p2 = person_name(settings, "person2")

    st.caption(month_label(year, month).capitalize())
    render_hero(settle)
    render_kpis(
        [
            ("Totalt i månaden", format_sek(settle["total"]), False),
            ("Betalt underlag", format_sek(settle["settled_total"]), False),
            (f"{p1} har lagt ut", format_sek(settle["person1_paid"]), False),
            (f"{p2} har lagt ut", format_sek(settle["person2_paid"]), False),
        ]
    )

    for key, name in (("person1", p1), ("person2", p2)):
        paid = settle[f"{key}_paid"]
        share = settle[f"{key}_share"]
        diff = round(paid - share, 2)
        st.markdown(
            f"""
            <div class="person-card">
              <div>
                <div class="person-name">{html.escape(name)}</div>
                <div class="person-meta">Ska stå för {html.escape(format_sek(share))} · skillnad {html.escape(format_sek(diff))}</div>
              </div>
              <div class="person-amount">{html.escape(format_sek(paid))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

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
    st.markdown('<div class="section-label">Totalt över tid</div>', unsafe_allow_html=True)

    years = available_years(expenses)
    year_choice = st.selectbox("År", ["Alla år"] + [str(year) for year in years])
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
            ("Obetalt", format_sek(totals["unpaid"]), True),
            ("Poster", str(len(selected)), False),
        ]
    )
    st.caption(f"Sammanställning för {scope_label}. {settle['summary']}")

    st.markdown('<div class="section-label">Månadsutveckling</div>', unsafe_allow_html=True)
    trend_chart(monthly_trend(selected))

    st.markdown('<div class="section-label">Kategorier</div>', unsafe_allow_html=True)
    breakdown = category_breakdown(selected)
    category_chart(breakdown)
    render_category_rows(breakdown)

    st.markdown('<div class="section-label">Per person</div>', unsafe_allow_html=True)
    render_person_cards(person_breakdown(selected, settings), settings)

    st.markdown('<div class="section-label">Exportera</div>', unsafe_allow_html=True)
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
    st.markdown('<div class="section-label">Inställningar</div>', unsafe_allow_html=True)

    if status["active"]:
        st.success(f"{status['label']}. {status['detail']}")
    else:
        st.warning(f"{status['label']}. {status['detail']}")

    if st.button("Uppdatera data", width="stretch"):
        try:
            load_app_data(force=True)
            flash("Datan är uppdaterad.")
        except StorageError as exc:
            flash(str(exc), "error")
        st.rerun()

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
        saved = st.form_submit_button("Spara inställningar", width="stretch", type="primary")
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

    st.markdown('<div class="section-label">Kategorier</div>', unsafe_allow_html=True)
    chips = "".join(
        f'<span class="status-chip" style="margin:0 0.35rem 0.35rem 0">{html.escape(name)}</span>'
        for name in settings["categories"]
    )
    st.markdown(chips, unsafe_allow_html=True)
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

    st.markdown('<div class="section-label">Så här sparas datan</div>', unsafe_allow_html=True)
    st.write(
        "När `GITHUB_TOKEN` och `GITHUB_REPO` finns i appens secrets sparas "
        "utgifterna i det privata datarepot. Annars används den lokala filen "
        "`data/expenses.json`, vilket räcker för utveckling men inte för "
        "Streamlit Community Cloud."
    )
    if password_is_configured():
        if st.button("Logga ut", width="stretch"):
            st.session_state["authenticated"] = False
            st.rerun()


def render_setup_needed() -> None:
    st.markdown(
        """
        <div class="login-card">
          <p class="login-kicker">Bogfors Ekonomi</p>
          <p class="login-title">Utgiftskollen</p>
          <p class="login-copy">Appen saknar lösenord. Lägg in <code>APP_PASSWORD</code> i secrets innan den används publikt.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.info(
        "På Streamlit Community Cloud: öppna appens Settings → Secrets och lägg till "
        "`APP_PASSWORD`. För lokal utveckling utan lösenord, sätt `DEV_NO_PASSWORD = true` "
        "i `.streamlit/secrets.toml` eller som miljövariabel."
    )


def render_login() -> None:
    st.markdown(
        """
        <div class="login-card">
          <p class="login-kicker">Bogfors Ekonomi</p>
          <p class="login-title">Logga in</p>
          <p class="login-copy">Ange hushållets lösenord för att öppna Utgiftskollen.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    remaining = lockout_remaining(
        int(st.session_state.get("failed_attempts") or 0),
        float(st.session_state.get("locked_until") or 0),
    )
    if remaining:
        st.error(f"För många felaktiga försök. Vänta {remaining} sekunder och försök igen.")
        return

    with st.form("login_form"):
        password = st.text_input("Lösenord", type="password")
        submitted = st.form_submit_button("Logga in", width="stretch", type="primary")

    if not submitted:
        return

    expected = load_auth_config()["APP_PASSWORD"]
    if passwords_match(password, expected):
        st.session_state["authenticated"] = True
        st.session_state["failed_attempts"] = 0
        st.session_state["locked_until"] = 0.0
        st.rerun()

    attempts, locked_until = register_failure(int(st.session_state.get("failed_attempts") or 0))
    st.session_state["failed_attempts"] = attempts
    st.session_state["locked_until"] = locked_until
    if locked_until:
        st.error("Fel lösenord. Kontot är tillfälligt låst efter flera misslyckade försök.")
    else:
        st.error("Fel lösenord. Försök igen.")


def require_access() -> bool:
    config = load_auth_config()
    if local_password_opt_out(config):
        return True
    if not password_is_configured(config):
        render_setup_needed()
        return False
    if st.session_state.get("authenticated"):
        return True
    render_login()
    return False


def main() -> None:
    inject_styles()
    ensure_state()
    st.session_state.setdefault("authenticated", False)
    st.session_state.setdefault("failed_attempts", 0)
    st.session_state.setdefault("locked_until", 0.0)
    show_flash()
    if not require_access():
        st.stop()
        return
    try:
        data = load_app_data()
    except StorageError as exc:
        st.error(str(exc))
        st.stop()
        return

    render_header(data)
    page = render_nav()
    pages = {
        "Hem": page_home,
        "Utgifter": page_expenses,
        "Avräkning": page_settlement,
        "Totalt": page_totals,
        "Inställningar": page_settings,
        "Lägg till": page_add,
    }
    pages.get(page, page_home)(data)


if __name__ == "__main__":
    main()
else:
    main()
