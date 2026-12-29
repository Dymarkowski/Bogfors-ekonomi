"""Utgiftskollen – månadsräkningar och delade köp för Dyfors Ekonomi."""

from __future__ import annotations

import html
import uuid
from datetime import date
from io import StringIO

import altair as alt
import pandas as pd
import streamlit as st

from auth import (
    load_auth_config,
    local_password_opt_out,
    lockout_remaining,
    password_is_configured,
    passwords_match,
    register_failure,
)
from logic import (
    BILL_FIXED,
    BILL_VARIABLE,
    MONTH_NAMES,
    SPLIT_DEFAULT,
    SPLIT_EQUAL,
    SPLIT_PERSON1,
    SPLIT_PERSON2,
    add_category,
    available_bill_periods,
    bill_has_amount,
    bill_settlement,
    bills_for_month,
    category_breakdown_from_bills,
    create_month_from_templates,
    export_rows,
    format_sek,
    mark_month_bills_paid,
    missing_amount_bills,
    month_label,
    month_name,
    monthly_bill_trend,
    move_template,
    new_template,
    normalize_data,
    person_name,
    purchase_balance,
    set_bill_amount,
    set_bill_paid,
    settle_up,
    split_label,
    utc_now_iso,
)
from storage import StorageError, load_data, persistence_status, save_data, update_data
from styles import inject_styles

st.set_page_config(
    page_title="Utgiftskollen · Dyfors Ekonomi",
    page_icon="◆",
    layout="centered",
    initial_sidebar_state="collapsed",
)

CACHE_TTL_SECONDS = 8
NAV_PRIMARY = ["Hem", "Delade köp", "Historik", "Mer"]
NAV_MORE = ["Poster", "Inställningar"]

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
    saved = save_data(normalize_data(data), message=message)
    st.session_state["data_cache"] = saved
    import time

    st.session_state["data_loaded_at"] = time.time()
    return saved


def commit_change(mutator, message: str) -> dict:
    """Spara en ändring utifrån senast lagrade data, inte sessionscachen."""
    saved = update_data(mutator, message=message)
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
    years = {year for year, _month in available_bill_periods(data.get("bills") or [])}
    today_year = date.today().year
    years.update({today_year - 1, today_year, today_year + 1, int(st.session_state["year"])})
    return sorted(years)


def period_selector(data: dict) -> tuple[int, int]:
    years = year_options(data)
    current_year = int(st.session_state["year"])
    current_month = int(st.session_state["month"])
    year_index = years.index(current_year) if current_year in years else years.index(date.today().year)
    col_year, col_month = st.columns(2)
    with col_year:
        year = st.selectbox("År", years, index=year_index, key="period_year")
    with col_month:
        month = st.selectbox(
            "Månad",
            list(range(1, 13)),
            index=current_month - 1,
            format_func=lambda m: MONTH_NAMES[m - 1].capitalize(),
            key="period_month",
        )
    st.session_state["year"] = int(year)
    st.session_state["month"] = int(month)
    return int(year), int(month)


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
    )


def trend_chart(rows: list[dict]) -> None:
    if not rows:
        st.markdown('<div class="empty-card">Det finns ingen historik att rita upp ännu.</div>', unsafe_allow_html=True)
        return
    df = pd.DataFrame(rows)
    df["etikett"] = df["total"].map(format_sek)
    chart = (
        alt.Chart(df)
        .mark_line(point=alt.OverlayMarkDef(filled=True, size=70), color="#E2B07A", strokeWidth=3)
        .encode(
            x=alt.X("label:N", title="", sort=list(df["label"])),
            y=alt.Y("total:Q", title="Totalt (kr)", axis=SWEDISH_AXIS),
            tooltip=[alt.Tooltip("label:N", title="Månad"), alt.Tooltip("etikett:N", title="Totalt")],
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
            <p class="brand-kicker">Dyfors Ekonomi</p>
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
        more_default = current if current in NAV_MORE else "Poster"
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


def render_hero(title: str, amount: str, copy: str) -> None:
    st.markdown(
        f"""
        <div class="hero-card">
          <div class="hero-kicker">{html.escape(title)}</div>
          <div class="hero-amount">{html.escape(amount)}</div>
          <div class="hero-copy">{html.escape(copy)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _bill_index(data: dict, bill_id: str) -> int | None:
    for index, bill in enumerate(data.get("bills") or []):
        if bill.get("id") == bill_id:
            return index
    return None


def render_bill_checklist(data: dict, bills: list[dict], *, editable_amount: bool = True) -> None:
    settings = data["settings"]
    if not bills:
        st.markdown('<div class="empty-card">Inga räkningar för den här månaden ännu.</div>', unsafe_allow_html=True)
        return

    for bill in bills:
        missing = not bill_has_amount(bill)
        amount_text = "Belopp saknas" if missing else format_sek(bill["amount"])
        kind_label = "Fast" if bill.get("kind") == BILL_FIXED else "Rörlig"
        status_text = "Betald" if bill.get("paid") else "Obetald"
        status_class = "paid" if bill.get("paid") else "unpaid"
        chip = '<span class="missing-chip">Belopp saknas</span>' if missing else ""
        st.markdown(
            f"""
            <div class="tx-row">
              <div class="tx-chip" style="background:{category_tone(bill["category"])}">{html.escape(category_mark(bill["category"]))}</div>
              <div>
                <div class="tx-title">{html.escape(bill["name"])} {chip}</div>
                <div class="tx-meta">{html.escape(kind_label)} · {html.escape(bill["category"])} · {html.escape(person_name(settings, bill["paid_by"]))}</div>
              </div>
              <div>
                <div class="tx-amount">{html.escape(amount_text)}</div>
                <span class="tx-status {status_class}">{status_text}</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if editable_amount and (missing or bill.get("kind") == BILL_VARIABLE):
            col_amount, col_save = st.columns([2, 1])
            with col_amount:
                new_amount = st.number_input(
                    f"Belopp för {bill['name']}",
                    min_value=0.0,
                    value=float(bill["amount"]) if bill_has_amount(bill) else 0.0,
                    step=1.0,
                    format="%.2f",
                    key=f"amount-{bill['id']}",
                    label_visibility="collapsed",
                )
            with col_save:
                if st.button("Spara belopp", key=f"save-amount-{bill['id']}", width="stretch"):
                    if new_amount <= 0:
                        flash("Ange ett belopp som är större än 0 kr.", "error")
                    else:
                        try:
                            commit_change(
                                lambda latest, bill_id=bill["id"], amount=float(new_amount): set_bill_amount(
                                    latest, bill_id, amount
                                ),
                                f"Fyll i belopp: {bill['name']}",
                            )
                            flash(f"{bill['name']} är ifylld med {format_sek(new_amount)}.")
                        except StorageError as exc:
                            flash(str(exc), "error")
                    st.rerun()

        toggle_label = "Markera som obetald" if bill.get("paid") else "Markera som betald"
        if st.button(toggle_label, key=f"toggle-bill-{bill['id']}", width="stretch"):
            try:
                commit_change(
                    lambda latest, bill_id=bill["id"]: set_bill_paid(latest, bill_id),
                    "Ändra betalstatus",
                )
                flash("Betalstatus uppdaterades.")
            except StorageError as exc:
                flash(str(exc), "error")
            st.rerun()


def page_home(data: dict) -> None:
    settings = data["settings"]
    year, month = period_selector(data)
    month_bills = bills_for_month(data.get("bills") or [], year, month)
    settle = bill_settlement(month_bills, settings)
    missing = missing_amount_bills(month_bills)

    st.markdown(
        f'<div class="section-label">{html.escape(month_label(year, month).capitalize())}</div>',
        unsafe_allow_html=True,
    )

    if not month_bills:
        st.markdown(
            '<div class="empty-card">Månaden har inga räkningar ännu. Skapa den från listan med fasta och rörliga poster.</div>',
            unsafe_allow_html=True,
        )
    if st.button(f"Skapa {month_name(month)}", width="stretch", type="primary"):
        if not data.get("bill_templates"):
            flash("Lägg först till fasta och rörliga poster under Mer → Poster.", "warning")
        else:
            updated, added, skipped = create_month_from_templates(data, year, month)
            if added:
                persist(updated, f"Skapa {month_label(year, month)}")
                extra = f" {skipped} fanns redan." if skipped else ""
                flash(f"{added} räkningar lades till för {month_label(year, month)}.{extra}")
            else:
                flash("Alla poster finns redan för den här månaden. Inga dubbletter skapades.", "warning")
        st.rerun()

    if missing:
        noun = "post saknar" if len(missing) == 1 else "poster saknar"
        st.markdown(
            f'<div class="warn-banner">{len(missing)} {noun} belopp</div>',
            unsafe_allow_html=True,
        )

    hero_amount = "Kvitt" if settle["direction"] == "even" and not settle["preliminary"] else (
        "Preliminärt" if settle["preliminary"] and settle["direction"] == "even" else format_sek(settle["amount"])
    )
    render_hero("Månadens avräkning", hero_amount, settle["summary"])
    st.caption(
        "Avräkningen gäller alla räkningar som har ett belopp. Varje person ansvarar för sina egna räkningar. "
        "Betald-status är en checklista och ändrar inte swish-beloppet."
    )

    render_kpis(
        [
            (f"{person_name(settings, 'person1')} betalar", format_sek(settle["person1_paid"]), False),
            (f"{person_name(settings, 'person2')} betalar", format_sek(settle["person2_paid"]), False),
            ("Månadens total", format_sek(settle["total"]), False),
            ("Betalda", f"{settle['paid_count']}/{settle['bill_count']}", True),
        ]
    )

    purchase_hint = purchase_balance(data.get("purchases") or [], data.get("settlements") or [], settings)
    if purchase_hint["direction"] != "even":
        st.caption(f"Delade köp, separat saldo: {purchase_hint['summary']}.")

    if month_bills:
        p1 = person_name(settings, "person1")
        p2 = person_name(settings, "person2")
        if st.button("Markera alla som betalda", width="stretch"):
            try:
                commit_change(
                    lambda latest, y=year, m=month: mark_month_bills_paid(latest, y, m, True),
                    "Markera alla som betalda",
                )
                flash("Alla räkningar i månaden är markerade som betalda.")
            except StorageError as exc:
                flash(str(exc), "error")
            st.rerun()
        col_p1, col_p2 = st.columns(2)
        with col_p1:
            if st.button(f"Markera {p1}s räkningar som betalda", width="stretch"):
                try:
                    commit_change(
                        lambda latest, y=year, m=month: mark_month_bills_paid(latest, y, m, True, "person1"),
                        f"Markera {p1}s räkningar som betalda",
                    )
                    flash(f"{p1}s räkningar är markerade som betalda.")
                except StorageError as exc:
                    flash(str(exc), "error")
                st.rerun()
        with col_p2:
            if st.button(f"Markera {p2}s räkningar som betalda", width="stretch"):
                try:
                    commit_change(
                        lambda latest, y=year, m=month: mark_month_bills_paid(latest, y, m, True, "person2"),
                        f"Markera {p2}s räkningar som betalda",
                    )
                    flash(f"{p2}s räkningar är markerade som betalda.")
                except StorageError as exc:
                    flash(str(exc), "error")
                st.rerun()
        if st.button("Markera alla som obetalda", width="stretch"):
            try:
                commit_change(
                    lambda latest, y=year, m=month: mark_month_bills_paid(latest, y, m, False),
                    "Markera alla som obetalda",
                )
                flash("Alla räkningar i månaden är markerade som obetalda.")
            except StorageError as exc:
                flash(str(exc), "error")
            st.rerun()

    st.markdown('<div class="section-label">Månadens räkningar</div>', unsafe_allow_html=True)
    render_bill_checklist(data, month_bills)


def page_purchases(data: dict) -> None:
    settings = data["settings"]
    balance = purchase_balance(data.get("purchases") or [], data.get("settlements") or [], settings)
    st.markdown('<div class="section-label">Delade köp</div>', unsafe_allow_html=True)
    hero_amount = "Kvitt" if balance["direction"] == "even" else format_sek(balance["amount"])
    render_hero("Löpande saldo", hero_amount, balance["summary"])
    st.caption("Det här saldot gäller bara små gemensamma köp och blandas inte med månadens räkningar.")

    if balance["direction"] != "even":
        if st.button("Gör upp", width="stretch", type="primary"):
            updated, payment = settle_up(data)
            if payment:
                persist(updated, "Gör upp delade köp")
                flash("Saldot är uppgjort och sparat i historiken.")
            st.rerun()

    with st.form("add_purchase", clear_on_submit=True):
        amount = st.number_input("Belopp (kr)", min_value=0.0, step=1.0, format="%.2f")
        description = st.text_input("Beskrivning", placeholder="Till exempel ICA, bensin eller lunch")
        purchase_date = st.date_input("Datum", value=date.today())
        paid_by = st.radio(
            "Vem betalade",
            ["person1", "person2"],
            format_func=lambda key: person_name(settings, key),
            horizontal=True,
        )
        split = st.radio(
            "Fördelning",
            [SPLIT_DEFAULT, SPLIT_EQUAL, SPLIT_PERSON1, SPLIT_PERSON2],
            format_func=lambda key: split_label(key, settings) if key != SPLIT_EQUAL else "Dela lika",
            horizontal=False,
        )
        submitted = st.form_submit_button("Spara köp", width="stretch", type="primary")
    if submitted:
        if amount <= 0:
            st.error("Ange ett belopp som är större än 0 kr.")
        else:
            now = utc_now_iso()
            data.setdefault("purchases", []).append(
                {
                    "id": str(uuid.uuid4()),
                    "date": purchase_date.isoformat(),
                    "description": description.strip() or "Köp",
                    "amount": round(float(amount), 2),
                    "paid_by": paid_by,
                    "split": split,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            persist(data, "Lägg till delat köp")
            flash(f"Köpet på {format_sek(amount)} sparades.")
            st.rerun()

    purchases = sorted(data.get("purchases") or [], key=lambda item: (item.get("date") or "", item.get("created_at") or ""), reverse=True)
    st.markdown('<div class="section-label">Köphistorik</div>', unsafe_allow_html=True)
    if not purchases:
        st.markdown('<div class="empty-card">Inga delade köp ännu.</div>', unsafe_allow_html=True)
    for purchase in purchases:
        st.markdown(
            f"""
            <div class="tx-row">
              <div class="tx-chip" style="background:#7DDBC3">Kö</div>
              <div>
                <div class="tx-title">{html.escape(purchase["description"])}</div>
                <div class="tx-meta">{html.escape(purchase["date"])} · {html.escape(person_name(settings, purchase["paid_by"]))} · {html.escape(split_label(purchase["split"], settings))}</div>
              </div>
              <div class="tx-amount">{html.escape(format_sek(purchase["amount"]))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander("Redigera eller ta bort"):
            with st.form(f"edit-purchase-{purchase['id']}"):
                new_amount = st.number_input("Belopp (kr)", min_value=0.0, value=float(purchase["amount"]), format="%.2f")
                new_description = st.text_input("Beskrivning", value=purchase["description"])
                new_date = st.date_input("Datum", value=date.fromisoformat(purchase["date"]))
                new_paid_by = st.radio(
                    "Vem betalade",
                    ["person1", "person2"],
                    index=0 if purchase["paid_by"] == "person1" else 1,
                    format_func=lambda key: person_name(settings, key),
                    horizontal=True,
                    key=f"purchase-payer-{purchase['id']}",
                )
                split_keys = [SPLIT_DEFAULT, SPLIT_EQUAL, SPLIT_PERSON1, SPLIT_PERSON2]
                new_split = st.radio(
                    "Fördelning",
                    split_keys,
                    index=split_keys.index(purchase["split"]) if purchase["split"] in split_keys else 0,
                    format_func=lambda key: split_label(key, settings),
                    key=f"purchase-split-{purchase['id']}",
                )
                save_edit = st.form_submit_button("Spara ändringar", width="stretch", type="primary")
            if save_edit and new_amount > 0:
                for item in data["purchases"]:
                    if item["id"] == purchase["id"]:
                        item.update(
                            {
                                "amount": round(float(new_amount), 2),
                                "description": new_description.strip() or "Köp",
                                "date": new_date.isoformat(),
                                "paid_by": new_paid_by,
                                "split": new_split,
                                "updated_at": utc_now_iso(),
                            }
                        )
                persist(data, "Redigera delat köp")
                flash("Köpet uppdaterades.")
                st.rerun()
            if st.button("Ta bort köp", key=f"delete-purchase-{purchase['id']}", width="stretch"):
                data["purchases"] = [item for item in data["purchases"] if item["id"] != purchase["id"]]
                persist(data, "Ta bort delat köp")
                flash("Köpet togs bort.")
                st.rerun()

    settlements = sorted(data.get("settlements") or [], key=lambda item: item.get("created_at") or "", reverse=True)
    if settlements:
        st.markdown('<div class="section-label">Uppgörelser</div>', unsafe_allow_html=True)
        for payment in settlements:
            st.markdown(
                f"""
                <div class="person-card">
                  <div>
                    <div class="person-name">{html.escape(payment["date"])} · {html.escape(payment["note"])}</div>
                    <div class="person-meta">{html.escape(person_name(settings, payment["from_person"]))} swishade {html.escape(person_name(settings, payment["to_person"]))}</div>
                  </div>
                  <div class="person-amount">{html.escape(format_sek(payment["amount"]))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def page_history(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="section-label">Historik</div>', unsafe_allow_html=True)
    bills = data.get("bills") or []
    trend = monthly_bill_trend(bills)
    total = round(sum(row["total"] for row in trend), 2)
    render_kpis(
        [
            ("Räkningar totalt", format_sek(total), False),
            ("Månader", str(len(trend)), False),
            ("Delade köp", str(len(data.get("purchases") or [])), False),
            ("Uppgörelser", str(len(data.get("settlements") or [])), True),
        ]
    )
    st.markdown('<div class="section-label">Månadsutveckling</div>', unsafe_allow_html=True)
    trend_chart(trend)

    st.markdown('<div class="section-label">Kategorier</div>', unsafe_allow_html=True)
    breakdown = category_breakdown_from_bills(bills)
    if not breakdown:
        st.markdown('<div class="empty-card">Inga ifyllda räkningar ännu.</div>', unsafe_allow_html=True)
    for row in breakdown:
        st.markdown(
            f"""
            <div class="cat-row">
              <div class="cat-name">{html.escape(row["category"])}</div>
              <div class="cat-amount">{html.escape(format_sek(row["amount"]))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    periods = list(reversed(available_bill_periods(bills)))
    if periods:
        st.markdown('<div class="section-label">Avräkning per månad</div>', unsafe_allow_html=True)
        for year, month in periods:
            settle = bill_settlement(bills_for_month(bills, year, month), settings)
            st.markdown(
                f"""
                <div class="person-card">
                  <div>
                    <div class="person-name">{html.escape(month_label(year, month).capitalize())}</div>
                    <div class="person-meta">{html.escape(settle["summary"])}</div>
                  </div>
                  <div class="person-amount">{html.escape(format_sek(settle["total"]))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    rows = export_rows(data)
    csv_buffer = StringIO()
    pd.DataFrame(rows).to_csv(csv_buffer, index=False, sep=";")
    st.download_button(
        "Ladda ner CSV",
        data=csv_buffer.getvalue().encode("utf-8-sig"),
        file_name="dyfors-ekonomi-utgifter.csv",
        mime="text/csv",
        width="stretch",
        disabled=not rows,
    )


def page_templates(data: dict) -> None:
    settings = data["settings"]
    st.markdown('<div class="section-label">Fasta och rörliga poster</div>', unsafe_allow_html=True)
    st.caption("Fasta poster har ett standardbelopp. Rörliga poster får belopp när månaden fylls i.")

    templates = sorted(data.get("bill_templates") or [], key=lambda item: item.get("sort_order", 0))
    if not templates:
        st.markdown('<div class="empty-card">Inga återkommande poster ännu.</div>', unsafe_allow_html=True)

    for template in templates:
        kind_label = "Fast" if template["kind"] == BILL_FIXED else "Rörlig"
        amount_text = (
            format_sek(template["default_amount"])
            if template["kind"] == BILL_FIXED and template.get("default_amount") is not None
            else "Belopp fylls i per månad"
        )
        st.markdown(
            f"""
            <div class="tx-row">
              <div class="tx-chip" style="background:{category_tone(template["category"])}">{html.escape(category_mark(template["category"]))}</div>
              <div>
                <div class="tx-title">{html.escape(template["name"])}</div>
                <div class="tx-meta">{html.escape(kind_label)} · {html.escape(template["category"])} · {html.escape(person_name(settings, template["paid_by"]))}</div>
              </div>
              <div class="tx-amount">{html.escape(amount_text)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        col_up, col_down = st.columns(2)
        with col_up:
            if st.button("Flytta upp", key=f"up-{template['id']}", width="stretch"):
                persist(move_template(data, template["id"], -1), "Ordna poster")
                st.rerun()
        with col_down:
            if st.button("Flytta ner", key=f"down-{template['id']}", width="stretch"):
                persist(move_template(data, template["id"], 1), "Ordna poster")
                st.rerun()
        with st.expander("Redigera eller ta bort"):
            with st.form(f"edit-template-{template['id']}"):
                name = st.text_input("Namn", value=template["name"])
                category = st.selectbox(
                    "Kategori",
                    settings["categories"],
                    index=settings["categories"].index(template["category"]) if template["category"] in settings["categories"] else 0,
                )
                kind = st.radio(
                    "Typ",
                    [BILL_FIXED, BILL_VARIABLE],
                    index=0 if template["kind"] == BILL_FIXED else 1,
                    format_func=lambda value: "Fast" if value == BILL_FIXED else "Rörlig",
                    horizontal=True,
                )
                paid_by = st.radio(
                    "Vem betalar",
                    ["person1", "person2"],
                    index=0 if template["paid_by"] == "person1" else 1,
                    format_func=lambda key: person_name(settings, key),
                    horizontal=True,
                )
                default_amount = st.number_input(
                    "Standardbelopp (kr)",
                    min_value=0.0,
                    value=float(template["default_amount"] or 0.0),
                    format="%.2f",
                )
                saved = st.form_submit_button("Spara post", width="stretch", type="primary")
            if saved:
                for item in data["bill_templates"]:
                    if item["id"] == template["id"]:
                        item.update(
                            {
                                "name": name.strip() or template["name"],
                                "category": category,
                                "kind": kind,
                                "paid_by": paid_by,
                                "default_amount": None if kind == BILL_VARIABLE else round(float(default_amount), 2),
                            }
                        )
                persist(data, "Redigera återkommande post")
                flash("Posten uppdaterades.")
                st.rerun()
            if st.button("Ta bort post", key=f"delete-template-{template['id']}", width="stretch"):
                data["bill_templates"] = [item for item in data["bill_templates"] if item["id"] != template["id"]]
                persist(data, "Ta bort återkommande post")
                flash("Posten togs bort. Redan skapade månader påverkas inte.")
                st.rerun()

    st.markdown('<div class="section-label">Ny post</div>', unsafe_allow_html=True)
    with st.form("add_template", clear_on_submit=True):
        name = st.text_input("Namn", placeholder="Till exempel Hyra eller El")
        category = st.selectbox("Kategori", settings["categories"])
        kind = st.radio("Typ", [BILL_FIXED, BILL_VARIABLE], format_func=lambda value: "Fast" if value == BILL_FIXED else "Rörlig", horizontal=True)
        paid_by = st.radio(
            "Vem betalar",
            ["person1", "person2"],
            format_func=lambda key: person_name(settings, key),
            horizontal=True,
        )
        default_amount = st.number_input("Standardbelopp för fast post (kr)", min_value=0.0, format="%.2f")
        submitted = st.form_submit_button("Lägg till post", width="stretch", type="primary")
    if submitted:
        if not name.strip():
            st.error("Ange ett namn.")
        elif kind == BILL_FIXED and default_amount <= 0:
            st.error("En fast post behöver ett standardbelopp.")
        else:
            data.setdefault("bill_templates", []).append(
                new_template(
                    name=name.strip(),
                    category=category,
                    kind=kind,
                    paid_by=paid_by,
                    default_amount=None if kind == BILL_VARIABLE else float(default_amount),
                    sort_order=len(data.get("bill_templates") or []),
                )
            )
            persist(data, f"Lägg till post: {name.strip()}")
            flash("Posten lades till.")
            st.rerun()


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
            f"Andel för {settings['person1_name']} (%)",
            min_value=0,
            max_value=100,
            value=int(round(float(settings["person1_share"]))),
            help="Samma fördelning gäller alla månadsräkningar. Delade köp kan välja en annan fördelning per köp.",
        )
        st.caption(f"Månadsräkningarna delas {share1}/{100 - share1}.")
        saved = st.form_submit_button("Spara inställningar", width="stretch", type="primary")
    if saved:
        name1 = person1.strip()
        name2 = person2.strip()
        if not name1 or not name2:
            st.error("Båda namnen behöver fyllas i.")
        elif name1.casefold() == name2.casefold():
            st.error("Välj två olika namn.")
        else:
            data["settings"]["person1_name"] = name1
            data["settings"]["person2_name"] = name2
            data["settings"]["person1_share"] = float(share1)
            persist(data, "Uppdatera inställningar")
            flash("Inställningarna sparades.")
            st.rerun()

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
        "räkningar och köp i det privata datarepot. Annars används den lokala filen "
        "`data/expenses.json`."
    )
    if password_is_configured():
        if st.button("Logga ut", width="stretch"):
            st.session_state["authenticated"] = False
            st.rerun()


def render_setup_needed() -> None:
    st.markdown(
        """
        <div class="login-card">
          <p class="login-kicker">Dyfors Ekonomi</p>
          <p class="login-title">Utgiftskollen</p>
          <p class="login-copy">Appen saknar lösenord. Lägg in <code>APP_PASSWORD</code> i secrets innan den används publikt.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.info(
        "På Streamlit Community Cloud: öppna appens Settings → Secrets och lägg till "
        "`APP_PASSWORD`. För lokal utveckling utan lösenord, sätt `DEV_NO_PASSWORD = true`."
    )


def render_login() -> None:
    st.markdown(
        """
        <div class="login-card">
          <p class="login-kicker">Dyfors Ekonomi</p>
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
        "Delade köp": page_purchases,
        "Historik": page_history,
        "Poster": page_templates,
        "Inställningar": page_settings,
    }
    pages.get(page, page_home)(data)


if __name__ == "__main__":
    main()
else:
    main()
