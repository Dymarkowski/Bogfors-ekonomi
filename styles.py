"""Visuell identitet för Utgiftskollen: mörk, premium och mobil först."""

from __future__ import annotations

import streamlit as st

FONT_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Manrope:wght@400;500;600;700;800&display=swap"
)

APP_CSS = f"""
@import url('{FONT_URL}');

:root {{
    --bg: #0b0d10;
    --bg-elevated: #12151b;
    --surface: #171b22;
    --surface-2: #1d222b;
    --line: rgba(255, 255, 255, 0.08);
    --line-strong: rgba(255, 255, 255, 0.14);
    --text: #f4f1ea;
    --muted: #9aa3ad;
    --faint: #6f7882;
    --accent: #e2b07a;
    --accent-ink: #1a140c;
    --mint: #7ddbc3;
    --amber: #e0a36a;
    --danger: #e08a7a;
    --shadow: 0 18px 40px rgba(0, 0, 0, 0.28);
    --radius: 22px;
    --font: "Manrope", "Segoe UI", sans-serif;
}}

html, body, [data-testid="stAppViewContainer"], .stApp {{
    background: var(--bg) !important;
    color: var(--text) !important;
    font-family: var(--font) !important;
}}

[data-testid="stHeader"],
[data-testid="stToolbar"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"],
#MainMenu,
footer,
.stAppDeployButton {{
    display: none !important;
    visibility: hidden !important;
    height: 0 !important;
}}

[data-testid="stSidebar"] {{
    background: #10141a !important;
    border-right: 1px solid var(--line);
}}

[data-testid="stSidebar"] * {{
    font-family: var(--font) !important;
}}

.block-container {{
    max-width: 720px !important;
    padding-top: 1.15rem !important;
    padding-bottom: 4.5rem !important;
    padding-left: 1.1rem !important;
    padding-right: 1.1rem !important;
}}

h1, h2, h3, h4, p, label, span, div {{
    font-family: var(--font);
}}

h1 {{
    font-weight: 700 !important;
    letter-spacing: -0.04em !important;
    font-size: 1.85rem !important;
    color: var(--text) !important;
}}

h2, h3 {{
    letter-spacing: -0.03em !important;
    color: var(--text) !important;
}}

.stCaption, [data-testid="stCaptionContainer"] {{
    color: var(--muted) !important;
}}

.app-top {{
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 1rem;
    margin-bottom: 1rem;
}}

.brand-kicker {{
    color: var(--accent);
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    margin: 0 0 0.2rem 0;
}}

.brand-title {{
    margin: 0;
    font-size: 1.7rem;
    font-weight: 800;
    letter-spacing: -0.045em;
    color: var(--text);
}}

.brand-sub {{
    margin: 0.15rem 0 0 0;
    color: var(--muted);
    font-size: 0.92rem;
}}

.status-chip {{
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    border: 1px solid var(--line);
    background: var(--surface);
    color: var(--muted);
    border-radius: 999px;
    padding: 0.35rem 0.7rem;
    font-size: 0.75rem;
    font-weight: 600;
    white-space: nowrap;
}}

.status-chip .dot {{
    width: 0.45rem;
    height: 0.45rem;
    border-radius: 50%;
    background: var(--amber);
}}

.status-chip.live .dot {{
    background: var(--mint);
}}

.hero-card,
.panel,
.quick-card,
.tx-row,
.person-card,
.cat-row {{
    background: linear-gradient(180deg, var(--surface-2) 0%, var(--surface) 100%);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
}}

.hero-card {{
    padding: 1.25rem 1.3rem 1.3rem 1.3rem;
    margin: 0.4rem 0 0.9rem 0;
}}

.hero-kicker {{
    color: var(--muted);
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
}}

.hero-amount {{
    margin-top: 0.35rem;
    font-size: 2.35rem;
    line-height: 1;
    font-weight: 800;
    letter-spacing: -0.05em;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
    color: var(--text);
}}

.hero-copy {{
    margin-top: 0.55rem;
    color: var(--muted);
    font-size: 0.95rem;
}}

.kpi-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.7rem;
    margin: 0.2rem 0 1rem 0;
}}

.kpi-card {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 18px;
    padding: 0.95rem 1rem;
}}

.kpi-label {{
    color: var(--muted);
    font-size: 0.76rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}}

.kpi-value {{
    margin-top: 0.28rem;
    color: var(--text);
    font-size: 1.28rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.kpi-card.accent {{
    border-color: rgba(226, 176, 122, 0.35);
    background: #1c1914;
}}

.kpi-card.accent .kpi-value {{
    color: var(--accent);
}}

.section-label {{
    margin: 1.25rem 0 0.65rem 0;
    color: var(--text);
    font-size: 1.02rem;
    font-weight: 700;
    letter-spacing: -0.03em;
}}

.quick-wrap {{
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 24px;
    padding: 1rem 1rem 0.35rem 1rem;
    margin-bottom: 1rem;
    box-shadow: var(--shadow);
}}

.quick-title {{
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: var(--accent);
    margin-bottom: 0.15rem;
}}

.quick-help {{
    color: var(--muted);
    font-size: 0.88rem;
    margin-bottom: 0.4rem;
}}

.tx-row {{
    display: grid;
    grid-template-columns: auto 1fr auto;
    gap: 0.8rem;
    align-items: center;
    padding: 0.9rem 1rem;
    margin-bottom: 0.35rem;
    box-shadow: none;
}}

.tx-chip {{
    width: 2.35rem;
    height: 2.35rem;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 0.72rem;
    font-weight: 800;
    letter-spacing: 0.02em;
    color: #10141a;
}}

.tx-title {{
    color: var(--text);
    font-weight: 700;
    letter-spacing: -0.02em;
}}

.tx-meta {{
    color: var(--muted);
    font-size: 0.8rem;
    margin-top: 0.12rem;
}}

.tx-amount {{
    text-align: right;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
    letter-spacing: -0.03em;
    color: var(--text);
}}

.tx-status {{
    display: block;
    margin-top: 0.15rem;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}}

.tx-status.paid {{ color: var(--mint); }}
.tx-status.unpaid {{ color: var(--amber); }}

.cat-row, .person-card {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.85rem 1rem;
    margin-bottom: 0.45rem;
    box-shadow: none;
}}

.cat-name, .person-name {{
    font-weight: 700;
    color: var(--text);
}}

.cat-meta, .person-meta {{
    color: var(--muted);
    font-size: 0.8rem;
    margin-top: 0.1rem;
}}

.cat-amount, .person-amount {{
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.bar-track {{
    height: 6px;
    background: rgba(255,255,255,0.06);
    border-radius: 99px;
    margin-top: 0.45rem;
    overflow: hidden;
}}

.bar-fill {{
    height: 100%;
    border-radius: 99px;
    background: var(--accent);
}}

.empty-card {{
    border: 1px dashed var(--line-strong);
    border-radius: 18px;
    padding: 1.1rem 1rem;
    color: var(--muted);
    background: rgba(255,255,255,0.02);
}}

div[data-testid="stVerticalBlockBorderWrapper"] {{
    background: var(--surface) !important;
    border: 1px solid var(--line) !important;
    border-radius: 22px !important;
}}

.stButton > button,
.stDownloadButton > button,
.stFormSubmitButton > button {{
    min-height: 2.85rem !important;
    border-radius: 14px !important;
    border: 1px solid var(--line-strong) !important;
    background: var(--surface-2) !important;
    color: var(--text) !important;
    font-family: var(--font) !important;
    font-weight: 700 !important;
    letter-spacing: -0.01em;
    box-shadow: none !important;
}}

.stFormSubmitButton > button {{
    background: var(--accent) !important;
    color: var(--accent-ink) !important;
    border-color: var(--accent) !important;
}}

.stButton > button:hover,
.stDownloadButton > button:hover,
.stFormSubmitButton > button:hover {{
    border-color: rgba(226, 176, 122, 0.55) !important;
    color: var(--text) !important;
}}

.stFormSubmitButton > button:hover,
button[kind="primaryFormSubmit"]:hover,
button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover,
[data-testid="stBaseButton-primaryFormSubmit"]:hover {{
    color: var(--accent-ink) !important;
    filter: brightness(1.04);
}}

.stButton > button[kind="primary"],
.stFormSubmitButton > button[kind="primary"],
.stFormSubmitButton > button[kind="primaryFormSubmit"],
button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primaryFormSubmit"],
button[data-testid="baseButton-primary"],
button[data-testid="stBaseButton-primary"],
[data-testid="stFormSubmitButton"] > button,
[data-testid="stBaseButton-primary"] {{
    background: var(--accent) !important;
    color: var(--accent-ink) !important;
    border-color: var(--accent) !important;
}}

[data-testid="stForm"] {{
    background: var(--surface) !important;
    border: 1px solid var(--line-strong) !important;
    border-radius: 24px !important;
    padding: 1rem 1rem 0.55rem 1rem !important;
}}

.stTextInput input,
.stNumberInput input,
.stTextArea textarea,
[data-baseweb="select"] > div,
[data-baseweb="input"] {{
    background: #10141a !important;
    color: var(--text) !important;
    border-color: var(--line-strong) !important;
    border-radius: 14px !important;
    font-family: var(--font) !important;
    font-variant-numeric: tabular-nums;
}}

.stNumberInput input {{
    font-size: 1.15rem !important;
    font-weight: 700 !important;
}}

[data-testid="stWidgetLabel"] p,
label, .stRadio label, .stCheckbox label {{
    color: var(--muted) !important;
    font-weight: 600 !important;
}}

[data-testid="stPills"] {{
    gap: 0.35rem !important;
}}
[data-testid="stPills"] button,
[data-testid="stSegmentedControl"] button {{
    border-radius: 999px !important;
    border: 1px solid var(--line) !important;
    background: var(--surface) !important;
    color: var(--muted) !important;
    font-weight: 700 !important;
    min-height: 2.35rem !important;
}}

[data-testid="stExpander"] {{
    background: var(--surface) !important;
    border: 1px solid var(--line) !important;
    border-radius: 16px !important;
}}

[data-testid="stAlert"] {{
    border-radius: 16px !important;
    border: 1px solid var(--line) !important;
}}

[data-testid="stDataFrame"] {{
    border: 1px solid var(--line);
    border-radius: 16px;
    overflow: hidden;
}}

hr {{
    border-color: var(--line) !important;
}}

.missing-chip {{
    display: inline-block;
    margin-left: 0.35rem;
    padding: 0.08rem 0.4rem;
    border-radius: 999px;
    background: rgba(224, 163, 106, 0.16);
    color: var(--amber);
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    vertical-align: middle;
}}

.warn-banner {{
    background: rgba(224, 163, 106, 0.12);
    border: 1px solid rgba(224, 163, 106, 0.35);
    color: var(--amber);
    border-radius: 14px;
    padding: 0.7rem 0.9rem;
    margin: 0.4rem 0 0.8rem 0;
    font-weight: 700;
}}

.login-card {{
    background: linear-gradient(180deg, var(--surface-2) 0%, var(--surface) 100%);
    border: 1px solid var(--line-strong);
    border-radius: 24px;
    padding: 1.4rem 1.3rem 0.4rem 1.3rem;
    margin-top: 1.4rem;
    box-shadow: var(--shadow);
}}

.login-kicker {{
    color: var(--accent);
    font-size: 0.74rem;
    font-weight: 700;
    letter-spacing: 0.16em;
    text-transform: uppercase;
    margin: 0 0 0.35rem 0;
}}

.login-title {{
    margin: 0;
    font-size: 1.8rem;
    font-weight: 800;
    letter-spacing: -0.045em;
    color: var(--text);
}}

.login-copy {{
    color: var(--muted);
    margin: 0.45rem 0 0.2rem 0;
}}

@media (max-width: 640px) {{
    .block-container {{
        padding-left: 0.85rem !important;
        padding-right: 0.85rem !important;
        padding-top: 0.9rem !important;
    }}
    .brand-title {{ font-size: 1.45rem; }}
    .hero-amount {{ font-size: 2.05rem; }}
    .kpi-value {{ font-size: 1.12rem; }}
    .app-top {{ align-items: flex-start; flex-direction: column; }}
}}
"""


def inject_styles() -> None:
    st.markdown(f"<style>{APP_CSS}</style>", unsafe_allow_html=True)
