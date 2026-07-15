import html
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import altair as alt
import pandas as pd
import streamlit as st

from project_workspace import (
    DEFAULT_MODEL,
    DEFAULT_PROJECT_SLUG,
    DEEPSEEK_BASE_URL,
    create_project,
    delete_project,
    ensure_default_project,
    list_projects,
    load_project_config,
    project_config_path,
    resolve_project_config,
    save_project_config,
)


APP_TITLE = "AI 自动化文献综述系统"
PROJECT_ROOT = Path(__file__).parent
APP_STATE_PATH = PROJECT_ROOT / ".app_state.json"
PIPELINE_STATE_DIR = PROJECT_ROOT / ".pipeline_jobs"
MODEL_OPTIONS = ["deepseek-v4-flash", "deepseek-v4-pro"]
MAX_LOOKBACK_DAYS = 3650
DEFAULT_LOOKBACK_DAYS = 365
MAX_TARGET_PAPERS = 500
DEFAULT_TARGET_PAPERS = 120
THEME_OPTIONS = ["跟随系统", "浅色", "深色"]
THEME_VALUE_BY_LABEL = {"跟随系统": "system", "浅色": "light", "深色": "dark"}
THEME_LABEL_BY_VALUE = {value: label for label, value in THEME_VALUE_BY_LABEL.items()}
THEME_CYCLE = {"system": "light", "light": "dark", "dark": "system"}
THEME_BUTTON_LABEL = {"system": "系统", "light": "浅色", "dark": "深色"}
THEME_BUTTON_ICON = {
    "system": ":material/routine:",
    "light": ":material/light_mode:",
    "dark": ":material/dark_mode:",
}
PAGE_OPTIONS = ["概览", "文献库", "技术分析", "情报简报", "完整综述"]
ANALYSIS_VIEWS = ["方法速览", "趋势图", "分类体系", "原始表"]
DEFAULT_APP_STATE = {
    "theme_preference": "system",
    "current_project_slug": DEFAULT_PROJECT_SLUG,
    "active_page": "概览",
    "deepseek_api_key": "",
    "console_model": DEFAULT_MODEL,
    "filters": {},
}
ARXIV_CATEGORY_OPTIONS = [
    "astro-ph.CO",
    "astro-ph.EP",
    "astro-ph.GA",
    "astro-ph.HE",
    "astro-ph.IM",
    "astro-ph.SR",
    "cond-mat.dis-nn",
    "cond-mat.mes-hall",
    "cond-mat.mtrl-sci",
    "cond-mat.other",
    "cond-mat.quant-gas",
    "cond-mat.soft",
    "cond-mat.stat-mech",
    "cond-mat.str-el",
    "cond-mat.supr-con",
    "cs.AI",
    "cs.AR",
    "cs.CC",
    "cs.CE",
    "cs.CG",
    "cs.CL",
    "cs.CR",
    "cs.CV",
    "cs.CY",
    "cs.DB",
    "cs.DC",
    "cs.DL",
    "cs.DM",
    "cs.DS",
    "cs.ET",
    "cs.FL",
    "cs.GL",
    "cs.GR",
    "cs.GT",
    "cs.HC",
    "cs.IR",
    "cs.IT",
    "cs.LG",
    "cs.LO",
    "cs.MA",
    "cs.MM",
    "cs.MS",
    "cs.NA",
    "cs.NE",
    "cs.NI",
    "cs.OH",
    "cs.OS",
    "cs.PF",
    "cs.PL",
    "cs.RO",
    "cs.SC",
    "cs.SD",
    "cs.SE",
    "cs.SI",
    "cs.SY",
    "econ.EM",
    "econ.GN",
    "econ.TH",
    "eess.AS",
    "eess.SP",
    "eess.IV",
    "eess.SY",
    "gr-qc",
    "hep-ex",
    "hep-lat",
    "hep-ph",
    "hep-th",
    "math.AC",
    "math.AG",
    "math.AP",
    "math.AT",
    "math.CA",
    "math.CO",
    "math.CT",
    "math.CV",
    "math.DG",
    "math.DS",
    "math.FA",
    "math.GM",
    "math.GN",
    "math.GR",
    "math.GT",
    "math.HO",
    "math.IT",
    "math.KT",
    "math.LO",
    "math.MG",
    "math.MP",
    "math.NA",
    "math.NT",
    "math.OA",
    "math.OC",
    "math.PR",
    "math.QA",
    "math.RA",
    "math.RT",
    "math.SG",
    "math.SP",
    "math.ST",
    "nlin.AO",
    "nlin.CD",
    "nlin.CG",
    "nlin.PS",
    "nlin.SI",
    "nucl-ex",
    "nucl-th",
    "physics.acc-ph",
    "physics.ao-ph",
    "physics.app-ph",
    "physics.atm-clus",
    "physics.atom-ph",
    "physics.bio-ph",
    "physics.chem-ph",
    "physics.class-ph",
    "physics.comp-ph",
    "physics.data-an",
    "physics.ed-ph",
    "physics.flu-dyn",
    "physics.gen-ph",
    "physics.geo-ph",
    "physics.hist-ph",
    "physics.ins-det",
    "physics.med-ph",
    "physics.optics",
    "physics.plasm-ph",
    "physics.pop-ph",
    "physics.soc-ph",
    "physics.space-ph",
    "q-bio.BM",
    "q-bio.CB",
    "q-bio.GN",
    "q-bio.MN",
    "q-bio.NC",
    "q-bio.OT",
    "q-bio.PE",
    "q-bio.QM",
    "q-bio.SC",
    "q-bio.TO",
    "q-fin.CP",
    "q-fin.EC",
    "q-fin.GN",
    "q-fin.MF",
    "q-fin.PM",
    "q-fin.PR",
    "q-fin.RM",
    "q-fin.ST",
    "q-fin.TR",
    "quant-ph",
    "stat.AP",
    "stat.CO",
    "stat.ME",
    "stat.ML",
    "stat.OT",
    "stat.TH",
]
ARXIV_DOMAIN_OPTIONS = {
    "AI / NLP / 信息检索": ["cs.AI", "cs.CL", "cs.LG", "cs.IR"],
    "多模态 / 计算机视觉": ["cs.CV", "cs.MM", "cs.AI", "cs.LG"],
    "机器人 / 具身智能": ["cs.RO", "cs.AI", "cs.CV", "cs.LG"],
    "通信 / 信号 / 光学": ["physics.optics", "eess.SP", "cs.IT", "cs.NI"],
    "安全 / 软件 / 系统": ["cs.CR", "cs.SE", "cs.SY", "cs.DC"],
    "医学 / 生物计算": ["q-bio.QM", "q-bio.NC", "q-bio.BM", "physics.med-ph"],
    "金融 / 经济": ["q-fin.RM", "q-fin.PM", "q-fin.ST", "econ.EM"],
    "统计 / 机器学习": ["stat.ML", "stat.ME", "stat.AP", "cs.LG"],
    "数学 / 优化": ["math.OC", "math.PR", "math.ST", "cs.DS"],
    "物理 / 天文": ["physics.optics", "quant-ph", "astro-ph.IM", "physics.data-an"],
}
ARXIV_ADVANCED_GROUPS = {
    "常用 AI / CS": [
        "cs.AI", "cs.CL", "cs.LG", "cs.IR", "cs.CV", "cs.MM", "cs.RO",
        "cs.SE", "cs.CR", "cs.DB", "cs.HC", "stat.ML",
    ],
    "计算机科学全类": [item for item in ARXIV_CATEGORY_OPTIONS if item.startswith("cs.")],
    "通信 / 信号 / 光学": [
        "eess.SP", "eess.AS", "eess.IV", "eess.SY", "cs.IT", "cs.NI",
        "physics.optics", "physics.app-ph", "physics.ins-det",
    ],
    "统计 / 数学": [
        item for item in ARXIV_CATEGORY_OPTIONS
        if item.startswith("stat.") or item.startswith("math.")
    ],
    "物理 / 天文": [
        item for item in ARXIV_CATEGORY_OPTIONS
        if item.startswith(("physics.", "astro-ph.", "cond-mat.", "hep-", "nucl-", "nlin."))
        or item in {"quant-ph", "gr-qc"}
    ],
    "生物 / 医学": [
        item for item in ARXIV_CATEGORY_OPTIONS
        if item.startswith("q-bio.") or item == "physics.med-ph"
    ],
    "金融 / 经济": [
        item for item in ARXIV_CATEGORY_OPTIONS
        if item.startswith("q-fin.") or item.startswith("econ.")
    ],
    "全部分类": ARXIV_CATEGORY_OPTIONS,
}
QUALITY_TIERS = {
    "全部论文": 0.0,
    "稳妥可用 ≥0.80": 0.8,
    "重点阅读 ≥0.85": 0.85,
    "高优先级 ≥0.90": 0.9,
    "近满分 ≥0.95": 0.95,
}
QUALITY_PRESETS = {
    0.0: "全部",
    0.8: "稳妥",
    0.85: "重点",
    0.9: "优先",
    0.95: "近满分",
}


st.set_page_config(page_title=APP_TITLE, layout="wide", page_icon="AS")


def default_app_state():
    return json.loads(json.dumps(DEFAULT_APP_STATE, ensure_ascii=False))


def load_app_state():
    state = default_app_state()
    if APP_STATE_PATH.exists():
        try:
            loaded = json.loads(APP_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state.update(loaded)
        except json.JSONDecodeError:
            pass
    state.setdefault("filters", {})
    if state.get("theme_preference") not in THEME_CYCLE:
        state["theme_preference"] = "system"
    if state.get("active_page") not in PAGE_OPTIONS:
        state["active_page"] = "概览"
    return state


def save_app_state(state=None):
    state = state or st.session_state.get("app_state", default_app_state())
    APP_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def set_app_state_value(key, value):
    state = st.session_state.setdefault("app_state", load_app_state())
    state[key] = value
    save_app_state(state)


def save_session_value(session_key, state_key=None):
    state_key = state_key or session_key
    set_app_state_value(state_key, st.session_state.get(session_key))


def initialize_runtime_state():
    if "app_state" not in st.session_state:
        st.session_state.app_state = load_app_state()
    app_state = st.session_state.app_state
    st.session_state.setdefault("theme_preference", app_state.get("theme_preference", "system"))
    st.session_state.setdefault("deepseek_api_key", app_state.get("deepseek_api_key", ""))
    st.session_state.setdefault("console_model", app_state.get("console_model", DEFAULT_MODEL))
    st.session_state.setdefault("current_project_slug", app_state.get("current_project_slug", DEFAULT_PROJECT_SLUG))
    st.session_state.setdefault("active_page", app_state.get("active_page", "概览"))
    if st.session_state.active_page not in PAGE_OPTIONS:
        st.session_state.active_page = "概览"


def filter_state_key(name):
    slug = st.session_state.get("current_project_slug", DEFAULT_PROJECT_SLUG)
    return f"{slug}:{name}"


def widget_key(name):
    slug = st.session_state.get("current_project_slug", DEFAULT_PROJECT_SLUG)
    return f"widget_{slug}_{name}"


def get_filter_value(name, default):
    filters = st.session_state.setdefault("app_state", load_app_state()).setdefault("filters", {})
    return filters.get(filter_state_key(name), default)


def ensure_widget_value(name, default, options=None):
    key = widget_key(name)
    if key not in st.session_state:
        value = get_filter_value(name, default)
        if options is not None and value not in options:
            value = default
        st.session_state[key] = value
    return key


def save_widget_value(name):
    key = widget_key(name)
    state = st.session_state.setdefault("app_state", load_app_state())
    state.setdefault("filters", {})[filter_state_key(name)] = st.session_state.get(key)
    save_app_state(state)


def save_transient_value(source_key, target_key=None):
    st.session_state[target_key or source_key] = st.session_state.get(source_key, "")


def set_filter_value(name, value):
    state = st.session_state.setdefault("app_state", load_app_state())
    state.setdefault("filters", {})[filter_state_key(name)] = value
    save_app_state(state)


def inject_theme(mode="system"):
    light_palette = {
        "scheme": "light",
        "page": "#f4f7f6",
        "panel": "#ffffff",
        "ink": "#1f1f1d",
        "muted": "#787774",
        "line": "#dfe8e4",
        "soft": "#edf3f0",
        "accent": "#177a62",
        "accent_soft": "#dff2eb",
        "warn": "#946a24",
        "warn_soft": "#fbf0d8",
        "danger": "#9b3b3b",
        "danger_soft": "#f8e7e7",
        "header": "rgba(244, 247, 246, 0.88)",
        "sidebar": "#edf3f0",
        "hero": "linear-gradient(135deg, #ffffff 0%, #edf8f4 58%, #e5f1ee 100%)",
        "copy": "#4f4e4b",
        "hover": "#e4eee9",
        "button": "#ffffff",
        "dialog": "#ffffff",
        "shadow": "rgba(26, 75, 61, .10)",
        "input": "#ffffff",
    }
    dark_palette = {
        "scheme": "dark",
        "page": "#111b18",
        "panel": "#182521",
        "ink": "#f1f0eb",
        "muted": "#a7a39a",
        "line": "#2b4039",
        "soft": "#21342e",
        "accent": "#6dd3ae",
        "accent_soft": "#183e33",
        "warn": "#ddb56f",
        "warn_soft": "#3b301e",
        "danger": "#ee9b9b",
        "danger_soft": "#3b2424",
        "header": "rgba(17, 27, 24, 0.90)",
        "sidebar": "#15231f",
        "hero": "linear-gradient(135deg, #1d302a 0%, #172722 65%, #14211e 100%)",
        "copy": "#d4d1ca",
        "hover": "#263b34",
        "button": "#1d302a",
        "dialog": "#182521",
        "shadow": "rgba(0, 0, 0, .22)",
        "input": "#1f211f",
    }

    def variable_block(palette):
        return "\n".join(
            [
                f"          --page: {palette['page']};",
                f"          --panel: {palette['panel']};",
                f"          --ink: {palette['ink']};",
                f"          --muted: {palette['muted']};",
                f"          --line: {palette['line']};",
                f"          --soft: {palette['soft']};",
                f"          --accent: {palette['accent']};",
                f"          --accent-soft: {palette['accent_soft']};",
                f"          --warn: {palette['warn']};",
                f"          --warn-soft: {palette['warn_soft']};",
                f"          --danger: {palette['danger']};",
                f"          --danger-soft: {palette['danger_soft']};",
                f"          --header-bg: {palette['header']};",
                f"          --sidebar-bg: {palette['sidebar']};",
                f"          --hero-bg: {palette['hero']};",
                f"          --copy: {palette['copy']};",
                f"          --hover: {palette['hover']};",
                f"          --button-bg: {palette['button']};",
                f"          --dialog-bg: {palette['dialog']};",
                f"          --shadow-strong: {palette['shadow']};",
                f"          --input-bg: {palette['input']};",
            ]
        )

    if mode == "system":
        palette = light_palette
        system_dark_css = f"""
        @media (prefers-color-scheme: dark) {{
          :root {{
            color-scheme: dark;
{variable_block(dark_palette)}
          }}
        }}
        """
    elif mode == "dark":
        palette = dark_palette
        system_dark_css = ""
    else:
        palette = light_palette
        system_dark_css = ""

    css = """
        <style>
        :root {
          color-scheme: __SCHEME__;
          --page: __PAGE__;
          --panel: __PANEL__;
          --ink: __INK__;
          --muted: __MUTED__;
          --line: __LINE__;
          --soft: __SOFT__;
          --accent: __ACCENT__;
          --accent-soft: __ACCENT_SOFT__;
          --warn: __WARN__;
          --warn-soft: __WARN_SOFT__;
          --danger: __DANGER__;
          --danger-soft: __DANGER_SOFT__;
          --header-bg: __HEADER__;
          --sidebar-bg: __SIDEBAR__;
          --hero-bg: __HERO__;
          --copy: __COPY__;
          --hover: __HOVER__;
          --button-bg: __BUTTON__;
          --dialog-bg: __DIALOG__;
          --shadow-strong: __SHADOW__;
          --input-bg: __INPUT__;
        }

        __SYSTEM_DARK_CSS__

        html, body {
          background: var(--page) !important;
        }

        .stApp::before {
          content: "";
          position: fixed;
          inset: 0;
          pointer-events: none;
          z-index: 0;
          opacity: .42;
          background-image:
            linear-gradient(color-mix(in srgb, var(--accent) 4%, transparent) 1px, transparent 1px),
            linear-gradient(90deg, color-mix(in srgb, var(--accent) 4%, transparent) 1px, transparent 1px),
            radial-gradient(circle at 78% 4%, color-mix(in srgb, var(--accent) 11%, transparent), transparent 30rem);
          background-size: 32px 32px, 32px 32px, auto;
          mask-image: linear-gradient(to bottom, #000, transparent 72%);
        }

        html, body, #root, .stApp, [data-testid="stAppViewContainer"],
        [data-testid="stMain"], [data-testid="stMainBlockContainer"],
        [data-testid="stVerticalBlock"] {
          background: var(--page) !important;
          color: var(--ink) !important;
          font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display",
            "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif;
          font-size: 15px;
        }

        [data-testid="stHeader"] { background: var(--header-bg) !important; }
        [data-testid="stSidebar"] {
          background: var(--sidebar-bg) !important;
          border-right: 1px solid var(--line) !important;
        }
        [data-testid="stSidebarContent"] {
          overflow-y: hidden !important;
        }
        [data-testid="stSidebarHeader"] {
          height: .35rem !important;
          min-height: .35rem !important;
          padding: 0 !important;
        }
        [data-testid="stLogoSpacer"],
        [data-testid="stSidebarCollapseButton"] {
          display: none !important;
        }
        [data-testid="stSidebarUserContent"] {
          height: 100dvh !important;
          max-height: 100dvh !important;
          overflow: hidden !important;
          padding: .72rem .68rem .72rem .72rem !important;
          box-sizing: border-box;
        }
        [data-testid="stSidebarUserContent"] > div {
          padding-top: 0 !important;
        }
        [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
          gap: 0;
        }
        [data-testid="stSidebar"] h3 {
          margin-top: 0 !important;
          margin-bottom: .15rem !important;
          line-height: 1.2 !important;
        }
        [data-testid="stSidebar"] * {
          letter-spacing: 0;
          color: var(--ink);
        }

        .block-container {
          max-width: 1180px;
          padding-top: 1.55rem;
          padding-bottom: 4rem;
        }

        h1, h2, h3, h4, h5, h6 {
          color: var(--ink) !important;
          letter-spacing: 0;
          font-weight: 650;
        }
        h1 { font-size: 1.58rem !important; line-height: 1.32; margin-bottom: .28rem; }
        h2 { font-size: 1.18rem !important; line-height: 1.4; margin-top: .45rem; }
        h3 { font-size: 1rem !important; line-height: 1.45; }
        p, li, .stMarkdown, [data-testid="stMarkdownContainer"] {
          color: var(--ink);
          font-size: .94rem;
          line-height: 1.68;
        }
        [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
          color: var(--muted) !important;
          font-size: .78rem !important;
          line-height: 1.55;
        }

        div[data-testid="stMetric"] {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .82rem .95rem;
          box-shadow: 0 1px 2px rgba(15, 15, 15, .03);
        }
        div[data-testid="stMetricLabel"] p {
          color: var(--muted) !important;
          font-size: .78rem !important;
        }
        div[data-testid="stMetricValue"] {
          color: var(--ink) !important;
          font-size: 1.35rem !important;
          line-height: 1.2;
        }

        .notion-card {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .95rem 1rem;
          box-shadow: 0 1px 2px rgba(15, 15, 15, .03);
        }
        .hero-card {
          background: var(--hero-bg) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: 1.18rem 1.25rem;
          box-shadow: 0 10px 28px var(--shadow-strong);
        }
        .eyebrow {
          color: var(--muted) !important;
          font-size: .74rem;
          font-weight: 600;
          letter-spacing: 0;
          margin-bottom: .3rem;
        }
        .hero-title {
          color: var(--ink) !important;
          font-size: 1.45rem;
          line-height: 1.35;
          font-weight: 670;
          margin: .08rem 0 .45rem;
        }
        .hero-copy {
          color: var(--copy) !important;
          font-size: .94rem;
          line-height: 1.72;
          max-width: 760px;
        }
        .section-title {
          display: flex;
          align-items: center;
          gap: .55rem;
          color: var(--ink) !important;
          font-size: .98rem;
          font-weight: 650;
          margin: .2rem 0 .8rem;
        }
        .section-title:before {
          content: "";
          width: .55rem;
          height: .55rem;
          border-radius: 50%;
          background: var(--accent);
        }
        .pill {
          display: inline-flex;
          align-items: center;
          gap: .35rem;
          border-radius: 999px;
          padding: .18rem .55rem;
          margin: .12rem .18rem .12rem 0;
          border: 1px solid var(--line);
          background: var(--soft);
          color: var(--copy) !important;
          font-size: .73rem;
          line-height: 1.5;
          white-space: normal;
        }
        .pill-good { background: var(--accent-soft) !important; color: var(--accent) !important; border-color: var(--line); }
        .pill-mid { background: var(--warn-soft) !important; color: var(--warn) !important; border-color: #eeddbb; }
        .pill-low { background: var(--danger-soft) !important; color: var(--danger) !important; border-color: #efcccc; }
        .mini-chip-row {
          display: flex;
          flex-wrap: wrap;
          gap: .32rem;
          margin: .24rem 0 .1rem;
        }
        .mini-chip {
          display: inline-flex;
          align-items: center;
          border: 1px solid var(--line);
          border-radius: 999px;
          background: var(--soft);
          color: var(--copy) !important;
          font-size: .7rem;
          line-height: 1.35;
          padding: .14rem .46rem;
        }
        .muted { color: var(--muted) !important; }
        .fineprint { color: var(--muted) !important; font-size: .82rem; line-height: 1.62; }
        .compact-copy {
          color: var(--copy) !important;
          font-size: .88rem;
          line-height: 1.6;
          margin: 0;
        }
        .status-line {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-left: 3px solid var(--accent) !important;
          border-radius: 8px;
          color: var(--copy) !important;
          font-size: .88rem;
          line-height: 1.58;
          padding: .72rem .9rem;
        }
        .status-line strong {
          color: var(--ink) !important;
          font-weight: 650;
        }
        .review-container {
          background: transparent !important;
          border: 0 !important;
          border-radius: 0;
          padding: 0;
        }
        .review-container h1 { font-size: 1.28rem !important; }
        .review-container h2 { font-size: 1.08rem !important; margin-top: 1rem; }
        .review-container h3 { font-size: .98rem !important; }
        .review-container p, .review-container li {
          font-size: .9rem !important;
          line-height: 1.72 !important;
        }
        .paper-title {
          font-size: .98rem;
          line-height: 1.5;
          font-weight: 650;
          color: var(--ink) !important;
          margin-bottom: .35rem;
        }
        .paper-meta {
          color: var(--muted) !important;
          font-size: .78rem;
          line-height: 1.6;
          margin-bottom: .45rem;
        }
        .field-label {
          color: var(--muted) !important;
          font-size: .76rem;
          margin-bottom: .16rem;
        }
        .field-value {
          color: var(--ink) !important;
          font-size: .93rem;
          line-height: 1.66;
          margin-bottom: .68rem;
        }
        .method-card {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .9rem .98rem;
          margin-bottom: .7rem;
          box-shadow: 0 1px 2px rgba(15, 15, 15, .03);
        }
        .method-card-title {
          color: var(--ink) !important;
          font-size: .94rem;
          line-height: 1.45;
          font-weight: 650;
          margin-bottom: .28rem;
        }
        .method-card-meta {
          color: var(--muted) !important;
          font-size: .72rem;
          line-height: 1.5;
          margin-bottom: .58rem;
        }
        .method-brief {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-left: 3px solid var(--accent) !important;
          border-radius: 8px;
          padding: .78rem .88rem;
          margin: .62rem 0 .22rem;
          box-shadow: 0 1px 2px rgba(15, 15, 15, .03);
        }
        .method-brief-title {
          color: var(--ink) !important;
          font-size: .9rem;
          line-height: 1.45;
          font-weight: 650;
          margin-bottom: .2rem;
        }
        .method-brief-meta {
          color: var(--muted) !important;
          font-size: .7rem;
          line-height: 1.45;
          margin-bottom: .48rem;
        }
        .method-brief-grid {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: .6rem;
        }
        .method-brief-label {
          color: var(--muted) !important;
          font-size: .66rem;
          line-height: 1.35;
          margin-bottom: .12rem;
        }
        .method-brief-value {
          color: var(--copy) !important;
          font-size: .8rem;
          line-height: 1.55;
          overflow-wrap: anywhere;
        }
        .method-grid {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: .58rem .82rem;
        }
        .method-field {
          min-width: 0;
        }
        .method-field-wide {
          grid-column: 1 / -1;
        }
        .method-label {
          color: var(--muted) !important;
          font-size: .68rem;
          line-height: 1.35;
          margin-bottom: .1rem;
        }
        .method-value {
          color: var(--copy) !important;
          font-size: .82rem;
          line-height: 1.58;
          overflow-wrap: anywhere;
        }
        @media (max-width: 780px) {
          .method-grid { grid-template-columns: 1fr; }
          .method-brief-grid { grid-template-columns: 1fr; }
          .method-field-wide { grid-column: auto; }
        }
        .gap-card {
          background: var(--warn-soft) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .9rem 1rem;
          margin-bottom: .7rem;
        }
        .gap-title {
          color: var(--warn) !important;
          font-weight: 650;
          margin-bottom: .35rem;
        }
        .side-shell {
          height: calc(100dvh - 1.44rem);
          min-height: 420px;
          display: flex;
          flex-direction: column;
          overflow: hidden;
        }
        .side-brand {
          display: flex;
          align-items: center;
          gap: .58rem;
          padding: .1rem .14rem .52rem;
          flex: 0 0 auto;
        }
        .side-brand-mark {
          position: relative;
          width: 1.62rem;
          height: 1.62rem;
          border-radius: 7px;
          display: inline-flex;
          align-items: center;
          justify-content: center;
          background: var(--accent-soft);
          color: var(--accent) !important;
          font-size: .95rem;
          font-weight: 720;
        }
        .side-brand-title {
          color: var(--ink) !important;
          font-size: 1.02rem;
          line-height: 1.2;
          font-weight: 680;
        }
        .side-brand-subtitle {
          color: var(--muted) !important;
          font-size: .68rem;
          line-height: 1.28;
          margin-top: .05rem;
        }
        .side-primary-actions {
          display: flex;
          flex-direction: column;
          gap: .1rem;
          padding-bottom: .62rem;
          border-bottom: 1px solid var(--line);
          flex: 0 0 auto;
        }
        .side-link {
          min-height: 2.08rem;
          display: flex;
          align-items: center;
          gap: .58rem;
          border-radius: 8px;
          padding: .28rem .48rem;
          color: var(--copy) !important;
          text-decoration: none !important;
          font-size: .86rem;
          font-weight: 590;
          line-height: 1.25;
        }
        .side-link:hover {
          background: var(--hover);
          color: var(--ink) !important;
        }
        .side-link-icon {
          width: 1.28rem;
          min-width: 1.28rem;
          color: var(--muted) !important;
          font-size: 1.03rem;
          line-height: 1;
          text-align: center;
        }
        .side-section-label {
          color: var(--muted) !important;
          font-size: .72rem;
          font-weight: 650;
          line-height: 1.3;
          padding: .78rem .2rem .36rem;
          flex: 0 0 auto;
        }
        .side-projects {
          min-height: 0;
          flex: 1 1 auto;
          overflow-y: auto;
          padding: 0 .12rem .58rem 0;
          scrollbar-width: thin;
        }
        .side-projects::-webkit-scrollbar {
          width: 6px;
        }
        .side-projects::-webkit-scrollbar-thumb {
          background: var(--line);
          border-radius: 999px;
        }
        .side-project-link {
          display: block;
          text-decoration: none !important;
          color: inherit !important;
          border-radius: 8px;
          margin-bottom: .16rem;
        }
        .side-project {
          display: grid;
          grid-template-columns: 1.15rem minmax(0, 1fr);
          gap: .46rem;
          align-items: start;
          border-radius: 8px;
          padding: .44rem .48rem;
          min-height: 2.38rem;
          border: 1px solid transparent;
        }
        .side-project-link:hover .side-project {
          background: var(--hover);
        }
        .side-project-active {
          background: var(--soft);
          border-color: var(--line);
        }
        .side-project-icon {
          color: var(--muted) !important;
          font-size: 1.02rem;
          line-height: 1.25;
          text-align: center;
        }
        .side-project-title {
          color: var(--ink) !important;
          font-size: .86rem;
          font-weight: 650;
          line-height: 1.28;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .side-project-meta {
          color: var(--muted) !important;
          font-size: .67rem;
          line-height: 1.34;
          margin-top: .08rem;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
        }
        .side-bottom {
          flex: 0 0 auto;
          border-top: 1px solid var(--line);
          padding: .58rem 0 .72rem;
          background: var(--sidebar-bg);
        }
        .side-current {
          border-radius: 8px;
          padding: .5rem .52rem;
          background: color-mix(in srgb, var(--panel) 70%, transparent);
          border: 1px solid var(--line);
          margin-bottom: .48rem;
        }
        .side-current-title {
          color: var(--ink) !important;
          font-size: .78rem;
          font-weight: 660;
          line-height: 1.32;
          overflow: hidden;
          text-overflow: ellipsis;
          white-space: nowrap;
          margin-bottom: .24rem;
        }
        .side-current-line {
          color: var(--muted) !important;
          font-size: .67rem;
          line-height: 1.42;
          overflow-wrap: anywhere;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
          overflow: hidden;
        }
        .side-bottom-actions {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: .28rem;
          margin-bottom: .34rem;
        }
        .side-mini-action {
          display: flex;
          align-items: center;
          justify-content: center;
          min-height: 2.02rem;
          border-radius: 7px;
          background: var(--button-bg);
          border: 1px solid var(--line);
          color: var(--ink) !important;
          text-decoration: none !important;
          font-size: .76rem;
          font-weight: 590;
          line-height: 1.2;
        }
        .side-mini-action:hover {
          background: var(--hover);
        }
        .side-mini-action-disabled {
          opacity: .42;
          cursor: not-allowed;
          pointer-events: none;
        }
        @media (max-height: 680px) {
          .side-shell { min-height: 360px; }
          .side-brand { padding-bottom: .34rem; }
          .side-primary-actions { padding-bottom: .38rem; }
          .side-section-label { padding-top: .5rem; padding-bottom: .25rem; }
          .side-current { display: none; }
          .side-bottom { padding: .42rem 0 .5rem; }
        }
        .hero-summary {
          display: grid;
          grid-template-columns: repeat(3, minmax(0, 1fr));
          gap: .55rem;
          margin-top: .8rem;
        }
        .hero-summary-item {
          background: color-mix(in srgb, var(--panel) 76%, transparent);
          border: 1px solid var(--line);
          border-radius: 8px;
          padding: .56rem .64rem;
          min-width: 0;
        }
        .hero-summary-label {
          color: var(--muted) !important;
          font-size: .7rem;
          line-height: 1.35;
          margin-bottom: .15rem;
        }
        .hero-summary-value {
          color: var(--ink) !important;
          font-size: .82rem;
          line-height: 1.45;
          font-weight: 560;
          overflow-wrap: anywhere;
        }
        @media (max-width: 760px) {
          .hero-summary { grid-template-columns: 1fr; }
        }
        .overview-scope {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: 1rem 1.05rem;
          box-shadow: 0 1px 2px rgba(15, 15, 15, .03);
        }
        .scope-list {
          display: grid;
          grid-template-columns: repeat(2, minmax(0, 1fr));
          gap: .55rem .85rem;
          margin-top: .78rem;
        }
        .scope-item {
          min-width: 0;
          border-top: 1px solid var(--line);
          padding-top: .52rem;
        }
        .scope-label {
          color: var(--muted) !important;
          font-size: .7rem;
          line-height: 1.35;
          margin-bottom: .16rem;
        }
        .scope-value {
          color: var(--ink) !important;
          font-size: .85rem;
          line-height: 1.48;
          font-weight: 560;
          overflow-wrap: anywhere;
        }
        .overview-stats {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: .65rem;
          margin: .9rem 0 .72rem;
        }
        .overview-stat {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .78rem .85rem;
          min-width: 0;
        }
        .overview-stat-label {
          color: var(--muted) !important;
          font-size: .72rem;
          line-height: 1.35;
          margin-bottom: .24rem;
        }
        .overview-stat-value {
          color: var(--ink) !important;
          font-size: 1.18rem;
          line-height: 1.25;
          font-weight: 650;
        }
        .overview-chart-card {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .78rem .85rem .6rem;
          min-height: 260px;
        }
        .chart-heading {
          color: var(--ink) !important;
          font-size: .9rem;
          font-weight: 650;
          margin-bottom: .45rem;
        }
        .category-bars {
          display: flex;
          flex-direction: column;
          gap: .48rem;
          padding-top: .24rem;
        }
        .category-bar-row {
          display: grid;
          grid-template-columns: minmax(118px, 1.2fr) minmax(120px, 1fr) 2.2rem;
          align-items: center;
          gap: .52rem;
        }
        .category-bar-label {
          color: var(--copy) !important;
          font-size: .78rem;
          line-height: 1.35;
          overflow-wrap: anywhere;
        }
        .category-bar-track {
          height: .48rem;
          border-radius: 999px;
          background: var(--soft);
          overflow: hidden;
        }
        .category-bar-fill {
          height: 100%;
          border-radius: inherit;
          background: var(--warn);
        }
        .category-bar-count {
          color: var(--ink) !important;
          font-size: .76rem;
          font-weight: 650;
          text-align: right;
        }
        .digest-card {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          padding: .72rem .85rem;
          margin-bottom: .55rem;
          color: var(--copy) !important;
          font-size: .88rem;
          line-height: 1.65;
        }
        .page-toc {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: .42rem;
          margin: .12rem 0 .8rem;
        }
        .page-toc a {
          display: inline-flex;
          align-items: center;
          min-height: 1.85rem;
          border-radius: 999px;
          border: 1px solid var(--line);
          background: var(--soft);
          color: var(--copy) !important;
          padding: .18rem .62rem;
          text-decoration: none !important;
          font-size: .75rem;
          line-height: 1.35;
          font-weight: 560;
        }
        .page-toc a:hover {
          background: var(--hover);
          color: var(--ink) !important;
          border-color: var(--accent);
        }
        .anchor-target {
          scroll-margin-top: 5.5rem;
        }
        @media (max-width: 900px) {
          .scope-list, .overview-stats { grid-template-columns: 1fr 1fr; }
        }
        @media (max-width: 640px) {
          .scope-list, .overview-stats { grid-template-columns: 1fr; }
        }
        .filter-strip {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: .35rem;
          margin: .35rem 0 .2rem;
        }
        .filter-strip .pill {
          font-size: .72rem;
          padding: .16rem .5rem;
          margin: 0;
        }
        .stButton button, .stDownloadButton button, .stLinkButton a {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          border-radius: 6px;
          border: 1px solid var(--line) !important;
          background: var(--button-bg) !important;
          color: var(--ink) !important;
          font-weight: 560;
          font-size: .86rem;
          min-height: 2.25rem;
          height: 2.25rem;
          max-height: 2.25rem;
          white-space: nowrap;
        }
        .stButton button p, .stDownloadButton button p, .stLinkButton a p {
          white-space: nowrap;
        }
        .stButton button:hover, .stDownloadButton button:hover, .stLinkButton a:hover {
          border-color: var(--line) !important;
          color: var(--ink) !important;
          background: var(--hover) !important;
        }

        [data-testid="stTextInput"] input,
        [data-testid="stTextArea"] textarea,
        [data-testid="stNumberInput"] input,
        [data-testid="stDateInput"] input,
        [data-testid="stTimeInput"] input,
        [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
        [data-testid="stMultiSelect"] div[data-baseweb="select"] > div {
          background: var(--input-bg) !important;
          color: var(--ink) !important;
          border-color: var(--line) !important;
          font-size: .92rem !important;
          min-height: 2.35rem;
        }
        [data-testid="stTextInput"] input::placeholder,
        [data-testid="stTextArea"] textarea::placeholder {
          color: var(--muted) !important;
          opacity: .75 !important;
        }
        [data-testid="stSelectbox"] *,
        [data-testid="stMultiSelect"] *,
        [data-testid="stNumberInput"] *,
        [data-testid="stSlider"] *,
        [data-testid="stRadio"] *,
        [data-testid="stPills"] *,
        [data-testid="stSegmentedControl"] *,
        [data-baseweb="select"] *,
        [data-baseweb="popover"] *,
        [data-baseweb="menu"] *,
        [role="listbox"] *,
        [role="option"] * {
          color: var(--ink) !important;
        }
        [data-baseweb="select"] svg,
        [data-baseweb="popover"] svg,
        [data-baseweb="menu"] svg {
          color: var(--muted) !important;
          fill: var(--muted) !important;
        }
        [data-baseweb="select"] input {
          color: var(--ink) !important;
        }
        [data-baseweb="select"] [class*="placeholder"],
        [data-baseweb="select"] [aria-disabled="true"] {
          color: var(--muted) !important;
        }
        [data-baseweb="tag"] {
          background: var(--accent-soft) !important;
          color: var(--ink) !important;
          border: 1px solid var(--line) !important;
          border-radius: 999px !important;
        }
        [data-baseweb="tag"] span,
        [data-baseweb="tag"] svg {
          color: var(--ink) !important;
          fill: var(--ink) !important;
        }
        [data-testid="stNumberInput"] button {
          background: var(--button-bg) !important;
          color: var(--ink) !important;
          border-color: var(--line) !important;
        }
        [data-testid="stSlider"] [data-baseweb="slider"] div {
          color: var(--ink) !important;
        }
        [data-testid="stSlider"] [role="slider"] {
          background: var(--accent) !important;
          border-color: var(--accent) !important;
          box-shadow: 0 0 0 1px var(--line) !important;
        }
        [data-testid="stPills"] button,
        button[data-testid="stBaseButton-pills"] {
          background: var(--soft) !important;
          color: var(--copy) !important;
          border: 1px solid var(--line) !important;
          border-radius: 999px !important;
        }
        [data-testid="stPills"] button[aria-pressed="true"],
        [data-testid="stPills"] button[data-selected="true"],
        button[data-testid="stBaseButton-pillsActive"] {
          background: var(--accent-soft) !important;
          color: var(--ink) !important;
          border-color: var(--accent) !important;
        }
        [data-testid="stPills"] button p {
          color: inherit !important;
        }
        [data-testid="stSegmentedControl"] button,
        button[data-testid="stBaseButton-segmented_control"] {
          background: var(--soft) !important;
          color: var(--copy) !important;
          border: 1px solid var(--line) !important;
          border-radius: 6px !important;
          min-height: 2.25rem;
        }
        [data-testid="stSegmentedControl"] button[aria-pressed="true"],
        [data-testid="stSegmentedControl"] button[data-selected="true"],
        button[data-testid="stBaseButton-segmented_controlActive"] {
          background: var(--accent-soft) !important;
          color: var(--ink) !important;
          border-color: var(--accent) !important;
        }
        [data-testid="stSegmentedControl"] button p,
        button[data-testid="stBaseButton-pills"] p,
        button[data-testid="stBaseButton-pillsActive"] p,
        button[data-testid="stBaseButton-segmented_control"] p,
        button[data-testid="stBaseButton-segmented_controlActive"] p {
          color: inherit !important;
          white-space: nowrap;
        }
        [data-testid="stTextInput"] label,
        [data-testid="stTextArea"] label,
        [data-testid="stNumberInput"] label,
        [data-testid="stSelectbox"] label,
        [data-testid="stMultiSelect"] label,
        [data-testid="stSlider"] label {
          color: var(--copy) !important;
          font-size: .78rem !important;
          font-weight: 560;
        }

        div[data-baseweb="tab-list"] {
          gap: .35rem;
          border-bottom: 1px solid var(--line) !important;
        }
        button[data-baseweb="tab"] {
          border-radius: 6px 6px 0 0;
          padding: .45rem .78rem;
          color: var(--muted) !important;
          font-size: .88rem;
        }
        button[data-baseweb="tab"][aria-selected="true"] {
          color: var(--ink) !important;
          background: var(--panel) !important;
        }
        div[data-testid="stExpander"] {
          background: var(--panel) !important;
          border: 1px solid var(--line) !important;
          border-radius: 8px !important;
        }
        .streamlit-expanderHeader, div[data-testid="stExpander"] summary {
          font-weight: 600;
          color: var(--ink) !important;
          font-size: .9rem;
        }
        [data-testid="stDataFrame"] {
          border: 1px solid var(--line) !important;
          border-radius: 8px;
          overflow: hidden;
          background: var(--panel) !important;
        }
        [data-testid="stCodeBlock"], pre {
          background: var(--soft) !important;
          color: var(--ink) !important;
          border-radius: 6px !important;
        }
        [data-testid="stMarkdownContainer"] code {
          background: var(--soft) !important;
          color: var(--ink) !important;
          border: 1px solid var(--line);
          border-radius: 4px;
          padding: .08rem .24rem;
        }
        [data-testid="stAlert"] {
          background: var(--panel) !important;
          color: var(--ink) !important;
          border: 1px solid var(--line) !important;
        }
        [data-testid="stAlert"] * {
          color: var(--ink) !important;
        }
        [data-testid="stCheckbox"] label,
        [data-testid="stCheckbox"] p,
        [data-testid="stToggle"] label,
        [data-testid="stToggle"] p {
          color: var(--ink) !important;
        }
        [data-baseweb="popover"], [data-baseweb="menu"],
        [data-baseweb="select"] ul,
        [role="listbox"] {
          background: var(--dialog-bg) !important;
          color: var(--ink) !important;
          border-color: var(--line) !important;
        }
        [data-baseweb="menu"] li,
        [role="option"] {
          background: var(--dialog-bg) !important;
          color: var(--ink) !important;
        }
        [data-baseweb="menu"] li:hover,
        [data-baseweb="menu"] li[aria-selected="true"],
        [role="option"]:hover,
        [role="option"][aria-selected="true"] {
          background: var(--accent-soft) !important;
          color: var(--ink) !important;
        }
        div[role="dialog"] {
          background: var(--dialog-bg) !important;
          color: var(--ink) !important;
        }
        div[role="dialog"] * {
          color: inherit;
        }
        hr {
          border-color: var(--line) !important;
        }

        /* Polished research-workspace layer */
        [data-testid="stHeader"] {
          backdrop-filter: blur(16px) saturate(140%);
          -webkit-backdrop-filter: blur(16px) saturate(140%);
          border-bottom: 1px solid color-mix(in srgb, var(--line) 65%, transparent);
        }
        .block-container {
          max-width: 1240px;
          padding-top: 1.9rem;
        }
        .block-container > [data-testid="stVerticalBlock"] {
          gap: 1rem;
        }
        h1 {
          font-size: clamp(1.65rem, 2.4vw, 2.05rem) !important;
          font-weight: 740 !important;
          letter-spacing: -.035em;
        }
        .overview-scope, .hero-card {
          position: relative;
          overflow: hidden;
          border-radius: 18px;
          padding: 1.45rem 1.55rem;
          box-shadow: 0 18px 46px var(--shadow-strong);
        }
        .overview-scope {
          border-color: color-mix(in srgb, var(--accent) 30%, var(--line)) !important;
          box-shadow: 0 0 0 1px color-mix(in srgb, var(--accent) 8%, transparent),
                      0 22px 60px var(--shadow-strong);
        }
        .overview-scope::after, .hero-card::after {
          content: "";
          position: absolute;
          width: 15rem;
          height: 15rem;
          right: -6rem;
          top: -8rem;
          border-radius: 50%;
          background: color-mix(in srgb, var(--accent) 12%, transparent);
          pointer-events: none;
        }
        .hero-title {
          font-size: clamp(1.35rem, 2.2vw, 1.85rem);
          letter-spacing: -.025em;
        }
        .scope-item {
          border-top-color: color-mix(in srgb, var(--line) 78%, transparent);
        }
        .overview-stat, div[data-testid="stMetric"], .notion-card,
        .method-card, .method-brief, .overview-chart-card, .digest-card,
        div[data-testid="stExpander"], [data-testid="stDataFrame"] {
          border-radius: 13px !important;
          box-shadow: 0 8px 24px color-mix(in srgb, var(--shadow-strong) 58%, transparent);
          transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease;
        }
        .overview-stat:hover, .notion-card:hover, .method-card:hover,
        .overview-chart-card:hover, .digest-card:hover {
          transform: translateY(-2px);
          border-color: color-mix(in srgb, var(--accent) 34%, var(--line)) !important;
          box-shadow: 0 14px 32px var(--shadow-strong);
        }
        .overview-stat {
          padding: .95rem 1rem;
          border-top: 3px solid color-mix(in srgb, var(--accent) 72%, transparent) !important;
        }
        .overview-stat::before {
          content: "";
          display: block;
          width: 1.7rem;
          height: 2px;
          margin-bottom: .6rem;
          background: var(--accent);
          box-shadow: 0 0 12px color-mix(in srgb, var(--accent) 60%, transparent);
        }
        .overview-stat-value {
          font-size: 1.35rem;
          letter-spacing: -.025em;
        }
        .side-brand-mark {
          width: 1.9rem;
          height: 1.9rem;
          border-radius: 10px;
          color: white !important;
          background: linear-gradient(145deg, var(--accent), color-mix(in srgb, var(--accent) 65%, #102e26));
          box-shadow: 0 7px 18px color-mix(in srgb, var(--accent) 28%, transparent);
        }
        .side-brand-mark::after {
          content: "";
          width: .38rem;
          height: .38rem;
          position: absolute;
          margin: -1.45rem -1.45rem 0 0;
          border-radius: 50%;
          background: #7fffd4;
          box-shadow: 0 0 10px #7fffd4;
        }
        .quality-grid {
          display: grid;
          grid-template-columns: repeat(4, minmax(0, 1fr));
          gap: .65rem;
          margin: .65rem 0 1rem;
        }
        .quality-cell {
          position: relative;
          overflow: hidden;
          padding: .8rem .9rem;
          border: 1px solid var(--line);
          border-radius: 12px;
          background: color-mix(in srgb, var(--panel) 90%, transparent);
        }
        .quality-cell::after {
          content: "";
          position: absolute;
          left: 0;
          bottom: 0;
          height: 2px;
          width: var(--score, 0%);
          background: var(--accent);
          box-shadow: 0 0 10px var(--accent);
        }
        .quality-label { color: var(--muted) !important; font-size: .7rem; margin-bottom: .22rem; }
        .quality-value { color: var(--ink) !important; font-size: 1.12rem; font-weight: 700; }
        .side-project-active {
          background: color-mix(in srgb, var(--accent-soft) 82%, var(--panel));
          border-color: color-mix(in srgb, var(--accent) 30%, var(--line));
          box-shadow: inset 3px 0 0 var(--accent);
        }
        .side-current {
          border-radius: 11px;
          box-shadow: 0 8px 20px color-mix(in srgb, var(--shadow-strong) 50%, transparent);
        }
        .stButton button, .stDownloadButton button, .stLinkButton a {
          border-radius: 9px;
          transition: transform .15s ease, box-shadow .15s ease, background .15s ease;
        }
        .stButton button:hover, .stDownloadButton button:hover, .stLinkButton a:hover {
          transform: translateY(-1px);
        }
        button[data-testid="stBaseButton-primary"] {
          background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent) 75%, #0d3b30)) !important;
          color: #fff !important;
          border-color: transparent !important;
          box-shadow: 0 9px 22px color-mix(in srgb, var(--accent) 28%, transparent);
        }
        button[data-testid="stBaseButton-primary"] p,
        button[data-testid="stBaseButton-primary"] span {
          color: #fff !important;
        }
        button[data-testid="stBaseButton-primary"]:hover {
          filter: brightness(1.06);
          color: #fff !important;
        }
        [data-testid="stSegmentedControl"] {
          padding: .25rem;
          border: 1px solid var(--line);
          border-radius: 11px;
          background: color-mix(in srgb, var(--panel) 74%, transparent);
        }
        [data-testid="stSegmentedControl"] button[aria-pressed="true"],
        [data-testid="stSegmentedControl"] button[data-selected="true"],
        button[data-testid="stBaseButton-segmented_controlActive"] {
          box-shadow: 0 4px 12px var(--shadow-strong);
        }
        input:focus, textarea:focus,
        [data-baseweb="select"] > div:focus-within {
          border-color: var(--accent) !important;
          box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 14%, transparent) !important;
        }
        @media (max-width: 760px) {
          .block-container { padding: 1rem .85rem 3rem; }
          .overview-scope, .hero-card { border-radius: 14px; padding: 1.1rem; }
          .overview-stats { gap: .5rem; }
          .overview-stat { padding: .75rem .8rem; }
          .quality-grid { grid-template-columns: 1fr 1fr; }
        }
        @media (prefers-reduced-motion: reduce) {
          *, *::before, *::after { transition: none !important; scroll-behavior: auto !important; }
        }
        </style>
        """
    for key, value in palette.items():
        css = css.replace("__" + key.upper() + "__", value)
    css = css.replace("__SYSTEM_DARK_CSS__", system_dark_css)
    st.markdown(css, unsafe_allow_html=True)


def safe_text(value, fallback=""):
    if value is None:
        return fallback
    if isinstance(value, float) and pd.isna(value):
        return fallback
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def normalize_title(title):
    return re.sub(r"\s+", " ", safe_text(title)).strip().lower()


def split_tags(value):
    if value is None:
        return []
    if isinstance(value, float) and pd.isna(value):
        return []
    if isinstance(value, list):
        return [safe_text(item).strip() for item in value if safe_text(item).strip()]
    text = safe_text(value).strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [safe_text(item).strip() for item in parsed if safe_text(item).strip()]
        except json.JSONDecodeError:
            pass
    return [item.strip() for item in re.split(r"[,，;；]\s*", text) if item.strip()]


def render_pills(values, kind=""):
    pills = []
    for value in values:
        if value:
            pills.append(
                f'<span class="pill {kind}">{html.escape(safe_text(value))}</span>'
            )
    return "".join(pills) or '<span class="pill">暂无标签</span>'


def render_anchor(anchor):
    st.markdown(f'<div id="{html.escape(anchor)}" class="anchor-target"></div>', unsafe_allow_html=True)


def render_toc(items):
    if not items:
        return
    links = "".join(
        f'<a href="#{html.escape(anchor)}">{html.escape(label)}</a>'
        for label, anchor in items
    )
    st.markdown(f'<div class="page-toc">{links}</div>', unsafe_allow_html=True)


def markdown_heading_toc(markdown_text, max_items=12):
    headings = []
    used = {}
    for line in safe_text(markdown_text).splitlines():
        match = re.match(r"^(#{2,3})\s+(.+?)\s*$", line.strip())
        if not match:
            continue
        level = len(match.group(1))
        title = clean_digest_point(match.group(2))
        if not title:
            continue
        base = re.sub(r"[^\w\u4e00-\u9fff]+", "-", title, flags=re.UNICODE).strip("-").lower()
        base = base or f"section-{len(headings) + 1}"
        used[base] = used.get(base, 0) + 1
        suffix = f"-{used[base]}" if used[base] > 1 else ""
        headings.append(
            {
                "level": level,
                "title": title,
                "anchor": f"review-{base}{suffix}",
            }
        )
        if len(headings) >= max_items:
            break
    return headings


def quality_label(confidence):
    try:
        score = float(confidence)
    except (TypeError, ValueError):
        score = 0
    if score >= 0.9:
        return "高优先级", "pill-good"
    if score >= 0.8:
        return "稳妥可用", "pill-good"
    if score >= 0.6:
        return "中等置信", "pill-mid"
    return "低置信", "pill-low"


def get_latest_output_dir(paths):
    outputs_dir = paths["outputs_dir"]
    latest_alias = outputs_dir / "latest"
    if latest_alias.exists():
        return latest_alias
    if not outputs_dir.exists():
        return None
    dirs = [path for path in outputs_dir.iterdir() if path.is_dir()]
    if not dirs:
        return None
    review_dirs = [path for path in dirs if (path / "review.md").exists()]
    return sorted(review_dirs or dirs)[-1]


def load_jsonl_cards(cards_path):
    cards_path = Path(cards_path)
    if not cards_path.exists():
        return pd.DataFrame()
    records = []
    with cards_path.open("r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return pd.DataFrame(records)


def load_card_extraction_metadata(cards_path):
    df = load_jsonl_cards(cards_path)
    if df.empty or "title" not in df:
        return pd.DataFrame()
    metadata_columns = [
        column
        for column in ["title", "extraction_profile", "extraction_topic", "extraction_scope_hash"]
        if column in df.columns
    ]
    if len(metadata_columns) <= 1:
        return pd.DataFrame()
    meta = df[metadata_columns].copy()
    meta["title"] = meta["title"].map(safe_text)
    meta["title_key"] = meta["title"].map(normalize_title)
    meta = meta.drop(columns=["title"]).drop_duplicates("title_key", keep="last")
    return meta


def load_sqlite_cards(db_path):
    db_path = Path(db_path)
    if not db_path.exists():
        return pd.DataFrame()
    try:
        conn = sqlite3.connect(db_path)
        df = pd.read_sql_query("SELECT * FROM papers", conn)
        conn.close()
        return df
    except Exception:
        return pd.DataFrame()


def load_raw_metadata(raw_path):
    raw_path = Path(raw_path)
    if not raw_path.exists():
        return pd.DataFrame()
    try:
        with raw_path.open("r", encoding="utf-8") as file:
            raw = json.load(file)
    except json.JSONDecodeError:
        return pd.DataFrame()
    if not isinstance(raw, list):
        return pd.DataFrame()

    rows = []
    for paper in raw:
        title = safe_text(paper.get("title")).strip()
        arxiv_id = safe_text(paper.get("arxiv_id")).strip()
        arxiv_base = re.sub(r"v\d+$", "", arxiv_id)
        rows.append(
            {
                "title_key": normalize_title(title),
                "abstract": paper.get("abstract"),
                "arxiv_id": arxiv_id,
                "arxiv_url": f"https://arxiv.org/abs/{arxiv_base}" if arxiv_base else "",
                "pdf_url": paper.get("pdf_url"),
                "authors": "; ".join(paper.get("authors", []))
                if isinstance(paper.get("authors"), list)
                else paper.get("authors"),
                "published": paper.get("published"),
                "updated": paper.get("updated"),
                "categories": ", ".join(paper.get("categories", []))
                if isinstance(paper.get("categories"), list)
                else paper.get("categories"),
                "primary_category": paper.get("primary_category"),
            }
        )
    return pd.DataFrame(rows)


@st.cache_data(show_spinner=False)
def load_papers(db_path, cards_path, raw_path):
    df = load_sqlite_cards(db_path)
    if df.empty:
        df = load_jsonl_cards(cards_path)
    if df.empty:
        return df

    df = df.copy()
    df["title"] = df["title"].map(safe_text)
    df["title_key"] = df["title"].map(normalize_title)
    if "confidence_level" in df:
        df["confidence_level"] = pd.to_numeric(df["confidence_level"], errors="coerce").fillna(0.5)
    else:
        df["confidence_level"] = 0.5

    raw_df = load_raw_metadata(raw_path)
    if not raw_df.empty:
        df = df.merge(raw_df, on="title_key", how="left")

    extraction_meta = load_card_extraction_metadata(cards_path)
    if not extraction_meta.empty:
        df = df.merge(extraction_meta, on="title_key", how="left", suffixes=("", "_jsonl"))
        for column in ["extraction_profile", "extraction_topic", "extraction_scope_hash"]:
            jsonl_column = f"{column}_jsonl"
            if jsonl_column not in df:
                continue
            if column in df:
                existing = df[column].map(safe_text).str.strip()
                df[column] = df[column].where(existing.ne(""), df[jsonl_column])
            else:
                df[column] = df[jsonl_column]
            df = df.drop(columns=[jsonl_column])

    for column in [
        "problem",
        "key_idea",
        "method",
        "dataset_or_scenario",
        "metrics",
        "results_summary",
        "innovation_type",
        "limitations",
        "best_fit_category",
        "abstract",
        "arxiv_id",
        "arxiv_url",
        "pdf_url",
        "authors",
        "published",
        "updated",
        "categories",
        "primary_category",
    ]:
        if column not in df:
            df[column] = ""
        df[column] = df[column].map(safe_text)

    df["year"] = pd.to_datetime(df["published"], errors="coerce").dt.year
    return df


def project_is_rag_scope(project_config):
    terms = project_config.get("arxiv", {}).get("search_terms", [])
    haystack = " ".join(
        [
            safe_text(project_config.get("topic")),
            *[safe_text(term) for term in terms],
        ]
    ).lower()
    return "rag" in haystack or "retrieval augmented" in haystack or "retrieval-augmented" in haystack


RAG_TEMPLATE_TERMS = {
    "general-purpose rag",
    "multi-modal rag",
    "multimodal rag",
    "question answering",
    "scientific & biomedical",
    "legal & financial",
    "recommendation systems",
    "time series analysis",
    "dialogue & conversational ai",
    "tabular & structured data",
    "code generation",
}


def has_unstamped_extraction(df):
    if df.empty or "extraction_profile" not in df:
        return False
    profiles = df["extraction_profile"].map(safe_text).str.strip()
    return bool(profiles.eq("").any())


def uses_legacy_rag_template(df, project_config):
    if df.empty or project_is_rag_scope(project_config):
        return False
    if "best_fit_category" not in df:
        return False
    categories = df["best_fit_category"].map(safe_text).str.strip().str.lower()
    template_hits = categories.isin(RAG_TEMPLATE_TERMS)
    if not bool(template_hits.any()):
        return False
    if "extraction_profile" not in df:
        return True
    profiles = df["extraction_profile"].map(safe_text).str.strip()
    return bool((template_hits & profiles.eq("")).any())


def render_legacy_extraction_notice(df, project_config):
    if uses_legacy_rag_template(df, project_config):
        st.warning(
            "当前项目包含旧版 RAG 专用抽取模板生成的卡片。下次点击“生成综述”时会自动重抽这些字段，研究方向、摘要和分类会按当前项目主题重新生成。",
            icon=":material/info:",
        )


@st.cache_data(show_spinner=False)
def load_comparison(latest_dir_string):
    if not latest_dir_string:
        return pd.DataFrame()
    path = Path(latest_dir_string) / "comparison.csv"
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def load_text(path):
    if path and Path(path).exists():
        return Path(path).read_text(encoding="utf-8")
    return ""


def extract_section_lines(review_text, header_pattern):
    lines = []
    active = False
    for line in safe_text(review_text).splitlines():
        stripped = line.strip()
        if not active:
            if re.search(header_pattern, stripped):
                active = True
            continue
        if stripped.startswith("#"):
            break
        if stripped and not stripped.startswith("!["):
            lines.append(stripped)
    return lines


def extract_digest_points(review_text, limit=5):
    section_specs = [
        (r"^##\s*摘要", ""),
        (r"^###\s*2\.1", "趋势："),
        (r"^###\s*2\.2", "方向："),
        (r"^###\s*4\.2", "场景："),
        (r"^##\s*6\.", "结论："),
    ]
    points = []
    for pattern, prefix in section_specs:
        lines = extract_section_lines(review_text, pattern)
        if not lines:
            continue
        if "4\\.2" in pattern:
            bullets = [clean_digest_point(line) for line in lines if line.startswith(("- ", "* ", "• "))]
            point = "；".join(item for item in bullets[:3] if item)
            if point:
                point = prefix + point
        else:
            point = clean_digest_point(lines[0])
            if prefix and point:
                point = prefix + point
        if point:
            points.append(point[:190] + ("..." if len(point) > 190 else ""))
        if len(points) >= limit:
            return points
    if points:
        return points

    points = []
    for line in safe_text(review_text).splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(("- ", "* ", "• ")):
            point = stripped[2:].strip()
        elif re.match(r"^\d+[.、]\s+", stripped):
            point = re.sub(r"^\d+[.、]\s+", "", stripped).strip()
        else:
            continue
        if point and len(point) <= 180:
            points.append(point)
        if len(points) >= limit:
            break
    if points:
        return points

    paragraphs = [
        line.strip()
        for line in safe_text(review_text).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    return [paragraph[:160] + ("..." if len(paragraph) > 160 else "") for paragraph in paragraphs[:limit]]


def clean_digest_point(text):
    point = safe_text(text).strip()
    point = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", point)
    point = re.sub(r"^\s*#{1,6}\s+", "", point)
    point = re.sub(r"^\s*[-*•]\s+", "", point)
    point = re.sub(r"^\s*\d+[.、]\s+", "", point)
    point = re.sub(r"\*\*([^*]+)\*\*", r"\1", point)
    point = re.sub(r"\*([^*]+)\*", r"\1", point)
    point = re.sub(r"`([^`]+)`", r"\1", point)
    return re.sub(r"\s+", " ", point).strip()


def load_future_directions(latest_dir):
    if not latest_dir:
        return {}
    path = latest_dir / "future_directions.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def load_trend_payload(latest_dir):
    if not latest_dir:
        return {}
    path = Path(latest_dir) / "trend_analysis.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def load_review_quality(latest_dir):
    if not latest_dir:
        return {}
    path = Path(latest_dir) / "review_quality.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def render_chart(path, caption=None):
    if not path:
        st.info("暂无图表。")
        return
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        st.info("暂无图表。")
        return
    try:
        st.image(str(path.resolve()), caption=caption, width="stretch")
    except Exception as exc:
        st.warning(f"图表暂时无法显示：{exc}")


def parse_terms(text):
    terms = []
    for line in safe_text(text).splitlines():
        item = line.strip().strip("-•").strip()
        if item:
            terms.append(item)
    return terms


def merge_unique(*groups):
    items = []
    seen = set()
    for group in groups:
        for item in group or []:
            if not item or item in seen:
                continue
            seen.add(item)
            items.append(item)
    return items


def reset_category_picker_state(state_key):
    prefixes = [
        f"{state_key}_visible_",
        f"{state_key}_advanced_group",
        f"{state_key}_domain",
        f"{state_key}_last_advanced_group",
    ]
    for key in list(st.session_state.keys()):
        if key in prefixes or any(key.startswith(prefix) for prefix in prefixes):
            st.session_state.pop(key, None)


def infer_category_domain(categories):
    selected = set(categories or [])
    best_group = "AI / NLP / 信息检索"
    best_score = 0
    for group, options in ARXIV_DOMAIN_OPTIONS.items():
        score = len(selected.intersection(options))
        if score > best_score:
            best_group = group
            best_score = score
    return best_group


def render_category_picker(label, state_key, selected_categories=None):
    selected_categories = [
        item for item in (selected_categories or st.session_state.get(state_key, []))
        if item in ARXIV_CATEGORY_OPTIONS
    ]
    if state_key not in st.session_state:
        st.session_state[state_key] = selected_categories

    st.markdown(f"##### {label}")
    domain_key = f"{state_key}_domain"
    last_domain_key = f"{state_key}_last_domain"
    if domain_key not in st.session_state:
        st.session_state[domain_key] = infer_category_domain(st.session_state.get(state_key, []))
    domain = st.selectbox(
        "研究领域",
        list(ARXIV_DOMAIN_OPTIONS.keys()),
        key=domain_key,
        help="选择领域后自动使用推荐 arXiv 分类；需要精细调整时打开高级分类。",
    )
    if st.session_state.get(last_domain_key) != domain:
        st.session_state[state_key] = ARXIV_DOMAIN_OPTIONS[domain][:]
        st.session_state[last_domain_key] = domain

    with st.expander("高级分类", expanded=False):
        group_key = f"{state_key}_advanced_group"
        if group_key not in st.session_state:
            st.session_state[group_key] = "常用 AI / CS"
        group = st.selectbox(
            "细分类范围",
            list(ARXIV_ADVANCED_GROUPS.keys()),
            key=group_key,
        )
        group_options = ARXIV_ADVANCED_GROUPS[group]
        current = [item for item in st.session_state.get(state_key, []) if item in ARXIV_CATEGORY_OPTIONS]
        visible_value = [item for item in current if item in group_options]
        visible_key = f"{state_key}_visible_{re.sub(r'[^a-zA-Z0-9]+', '_', group)}"
        last_group_key = f"{state_key}_last_advanced_group"
        if st.session_state.get(last_group_key) != group or visible_key not in st.session_state:
            st.session_state[visible_key] = visible_value
            st.session_state[last_group_key] = group
        picked_visible = st.multiselect(
            "手动选择 arXiv 分类",
            group_options,
            key=visible_key,
        )
        hidden_selected = [item for item in current if item not in group_options]
        st.session_state[state_key] = merge_unique(hidden_selected, picked_visible)

    selected = st.session_state[state_key]
    if selected:
        chips = "".join(f'<span class="mini-chip">{html.escape(item)}</span>' for item in selected)
        st.markdown(f'<div class="mini-chip-row">{chips}</div>', unsafe_allow_html=True)
    else:
        st.caption("尚未选择分类。")
    return selected


def unique_items(values, limit=None):
    seen = set()
    items = []
    for value in values or []:
        item = re.sub(r"\s+", " ", safe_text(value)).strip()
        if not item:
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
        if limit and len(items) >= limit:
            break
    return items


def infer_lookback_days_from_brief(brief, default=DEFAULT_LOOKBACK_DAYS):
    text = safe_text(brief)
    lower = text.lower()
    chinese_numbers = {
        "一": 1,
        "两": 2,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    patterns = [
        (r"(\d+)\s*(?:year|years|yr|yrs)", 365),
        (r"(\d+)\s*年", 365),
        (r"(\d+)\s*(?:month|months|mo|mos)", 30),
        (r"(\d+)\s*个月", 30),
    ]
    for pattern, multiplier in patterns:
        match = re.search(pattern, lower)
        if match:
            return max(1, min(int(match.group(1)) * multiplier, MAX_LOOKBACK_DAYS))

    for zh, number in chinese_numbers.items():
        if f"{zh}年" in text or f"近{zh}年" in text:
            return max(1, min(number * 365, MAX_LOOKBACK_DAYS))
    if "半年" in text or "6个月" in text or "six months" in lower:
        return 180
    if "十年" in text or "decade" in lower:
        return MAX_LOOKBACK_DAYS
    if "五年" in text:
        return 5 * 365
    if "三年" in text:
        return 3 * 365
    return default


def extract_json_object(text):
    content = safe_text(text).strip()
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.MULTILINE).strip()
    start = content.find("{")
    end = content.rfind("}") + 1
    if start == -1 or end <= start:
        raise ValueError("未找到 JSON 对象。")
    return json.loads(content[start:end])


def normalize_scope_suggestion(payload, brief):
    payload = payload if isinstance(payload, dict) else {}
    brief_text = safe_text(brief).strip()
    project_name = safe_text(payload.get("project_name")).strip() or brief_text[:36] or "New Survey"
    topic = safe_text(payload.get("topic")).strip() or brief_text or project_name
    terms = unique_items(payload.get("search_terms") or payload.get("terms") or [], limit=10)
    categories = [
        category
        for category in unique_items(payload.get("categories") or [], limit=5)
        if category in ARXIV_CATEGORY_OPTIONS
    ]
    try:
        lookback_days = int(payload.get("lookback_days", 14) or 14)
    except (TypeError, ValueError):
        lookback_days = 14
    lookback_days = max(1, min(lookback_days, MAX_LOOKBACK_DAYS))
    notes = safe_text(payload.get("scope_notes") or payload.get("rationale")).strip()

    if not terms:
        fallback = local_scope_suggestion(brief_text)
        terms = fallback["search_terms"]
    if not categories:
        categories = ["cs.CL", "cs.IR"]

    return {
        "project_name": project_name,
        "topic": topic,
        "search_terms": terms,
        "categories": categories,
        "lookback_days": lookback_days,
        "scope_notes": notes,
    }


def local_scope_suggestion(brief):
    text = safe_text(brief).strip()
    lower = text.lower()
    terms = [text] if text else []
    categories = ["cs.CL", "cs.IR"]

    presets = [
        (["graphrag", "graph rag"], ["graph retrieval augmented generation", "GraphRAG", "knowledge graph RAG", "graph-based retrieval", "graph question answering"], ["cs.CL", "cs.IR", "cs.AI"]),
        (["optical", "optic", "fiber", "fibre", "photonic", "lifi", "visible light communication", "free-space optical", "光通信", "光纤", "光网络", "光无线", "光子"], ["optical communication", "fiber optic communication", "free-space optical communication", "visible light communication", "optical wireless communication", "LiFi", "coherent optical transmission", "optical networks", "photonic integrated circuits", "optical signal processing"], ["physics.optics", "eess.SP", "cs.IT", "cs.NI"]),
        (["wireless", "communication", "networking", "通信", "无线", "网络"], ["wireless communication", "communication networks", "signal processing", "network optimization", "information theory", "6G communication"], ["eess.SP", "cs.IT", "cs.NI", "cs.LG"]),
        (["embodied", "robot", "robotics", "具身", "机器人"], ["embodied artificial intelligence", "vision-language-action model", "vision-language navigation", "robotic manipulation", "robot learning", "embodied multimodal learning"], ["cs.AI", "cs.CV", "cs.RO", "cs.LG"]),
        (["graph", "knowledge graph", "知识图谱", "图谱"], ["knowledge graph reasoning", "graph neural networks", "graph representation learning", "graph-based reasoning", "graph question answering"], ["cs.AI", "cs.LG", "cs.DB"]),
        (["multimodal", "vision", "image", "video", "多模态", "视觉", "图像", "视频"], ["multimodal learning", "vision-language models", "image-text alignment", "video understanding", "multimodal reasoning", "visual question answering"], ["cs.CV", "cs.MM", "cs.CL", "cs.AI"]),
        (["agent", "agentic", "智能体", "代理"], ["LLM agents", "autonomous agents", "multi-agent systems", "tool-augmented language models", "planning and reasoning agents"], ["cs.AI", "cs.CL", "cs.LG"]),
        (["medical", "clinical", "biomedical", "医学", "临床", "生物"], ["medical artificial intelligence", "clinical natural language processing", "biomedical language models", "medical image analysis", "healthcare decision support"], ["cs.CL", "cs.CV", "cs.AI"]),
        (["code", "program", "software", "代码", "编程"], ["code generation", "software engineering agents", "program repair", "repository-level code understanding", "automated software engineering"], ["cs.SE", "cs.CL", "cs.AI"]),
        (["recommend", "推荐"], ["recommender systems", "LLM recommender systems", "conversational recommendation", "knowledge-aware recommendation"], ["cs.IR", "cs.AI", "cs.CL"]),
    ]

    for keywords, preset_terms, preset_categories in presets:
        if any(keyword in lower or keyword in text for keyword in keywords):
            terms.extend(preset_terms)
            categories = [category for category in preset_categories if category in ARXIV_CATEGORY_OPTIONS]
            break

    if text:
        terms.extend([f"{text} survey", f"{text} benchmark", f"{text} large language model"])
    if "rag" in lower or "retrieval augmented" in lower or "检索增强" in text:
        terms.extend(["retrieval augmented generation", "large language model retrieval"])

    return normalize_scope_suggestion(
        {
            "project_name": text[:36] or "New Survey",
            "topic": text or "New Literature Survey",
            "search_terms": unique_items(terms, limit=8),
            "categories": categories,
            "lookback_days": infer_lookback_days_from_brief(text),
            "scope_notes": "未调用模型，已根据本地规则生成可编辑的检索草案。",
        },
        text,
    )


def suggest_project_scope(brief, api_key=None, model=None):
    brief_text = safe_text(brief).strip()
    if not brief_text:
        raise ValueError("请先写一句研究方向。")
    if not api_key:
        return local_scope_suggestion(brief_text), "local"

    prompt = f"""
你是文献综述检索策略助手。请根据用户给出的模糊研究方向，为 arXiv 自动综述项目生成检索范围。

用户研究方向：
{brief_text}

只返回一个 JSON 对象，不要解释。字段必须为：
- project_name: 简短项目名，适合作为侧边栏卡片标题
- topic: 更正式的英文综述主题
- search_terms: 6 到 10 个英文检索短语，适合 arXiv 搜索，覆盖同义词、上位词和常见论文表述
- categories: 2 到 4 个 arXiv 分类，只能从这个列表中选择：{", ".join(ARXIV_CATEGORY_OPTIONS)}
- lookback_days: 建议检索时间跨度，1 到 {MAX_LOOKBACK_DAYS} 的整数；365 表示近一年，1095 表示近三年，3650 表示近十年
- scope_notes: 一句话说明为什么这样拆关键词和分类
"""
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)
        response = client.chat.completions.create(
            model=model or DEFAULT_MODEL,
            messages=[
                {"role": "system", "content": "你只输出合法 JSON。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=1000,
        )
        content = response.choices[0].message.content
        return normalize_scope_suggestion(extract_json_object(content), brief_text), "ai"
    except Exception as exc:
        suggestion = local_scope_suggestion(brief_text)
        suggestion["scope_notes"] = f"AI 拆解暂时失败，已使用本地规则生成草案：{safe_text(exc)[:120]}"
        return suggestion, "local"


def default_fetch_settings(config):
    arxiv_config = config.get("arxiv", {})
    incremental = config.get("incremental", {})
    terms = arxiv_config.get("search_terms", [])
    categories = arxiv_config.get("categories", [])
    return {
        "topic": safe_text(config.get("topic", "")).strip()
        or safe_text(config.get("project", {}).get("name"), "").strip()
        or "Literature Survey",
        "terms": [safe_text(term).strip() for term in terms if safe_text(term).strip()],
        "categories": [safe_text(category).strip() for category in categories if safe_text(category).strip()],
        "lookback_days": int(incremental.get("lookback_days", 7) or 7),
        "target_papers": int(arxiv_config.get("target_papers", DEFAULT_TARGET_PAPERS) or DEFAULT_TARGET_PAPERS),
        "source": "arxiv",
        "journal": "",
    }


def resolve_app_paths(slug):
    config_path = project_config_path(slug)
    config = resolve_project_config(config_path)
    return {
        "project_dir": Path(config["project"]["dir"]),
        "config_path": Path(config["project"]["config_path"]),
        "raw_path": Path(config["output"]["raw_papers"]),
        "cards_path": Path(config["output"]["paper_cards"]),
        "db_path": Path(config["output"]["db_path"]),
        "outputs_dir": Path(config["output"]["outputs_dir"]),
        "last_fetch_path": Path(config["incremental"]["last_fetch_file"]),
    }


def load_last_fetch_time(last_fetch_path):
    last_fetch_path = Path(last_fetch_path)
    if not last_fetch_path.exists():
        return "尚未记录"
    text = last_fetch_path.read_text(encoding="utf-8").strip()
    if not text:
        return "尚未记录"
    parsed = pd.to_datetime(text, errors="coerce")
    if pd.isna(parsed):
        return text
    if parsed.tzinfo is None:
        parsed = parsed.tz_localize("UTC")
    return parsed.tz_convert("Asia/Shanghai").strftime("%Y-%m-%d %H:%M")


@st.cache_data(show_spinner=False)
def load_pipeline_status(raw_path, cards_path, db_path, last_fetch_path):
    raw_count = 0
    card_count = 0
    db_count = 0
    pending_count = 0
    latest_paper = "暂无"

    raw_titles = set()
    raw_path = Path(raw_path)
    cards_path = Path(cards_path)
    db_path = Path(db_path)

    if raw_path.exists():
        try:
            with raw_path.open("r", encoding="utf-8") as file:
                raw = json.load(file)
            if isinstance(raw, list):
                raw_count = len(raw)
                raw_titles = {safe_text(item.get("title")).strip() for item in raw if item.get("title")}
                dates = pd.to_datetime([item.get("published") for item in raw], errors="coerce")
                if len(dates) and not dates.isna().all():
                    latest_paper = dates.max().strftime("%Y-%m-%d")
        except Exception:
            pass

    card_titles = set()
    if cards_path.exists():
        with cards_path.open("r", encoding="utf-8") as file:
            for line in file:
                if not line.strip():
                    continue
                try:
                    card = json.loads(line)
                    card_count += 1
                    if card.get("title"):
                        card_titles.add(safe_text(card.get("title")).strip())
                except json.JSONDecodeError:
                    continue

    if raw_titles:
        pending_count = len(raw_titles - card_titles)

    if db_path.exists():
        try:
            conn = sqlite3.connect(db_path)
            db_count = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
            conn.close()
        except Exception:
            db_count = 0

    return {
        "raw_count": raw_count,
        "card_count": card_count,
        "db_count": db_count,
        "pending_count": pending_count,
        "latest_paper": latest_paper,
        "last_fetch": load_last_fetch_time(last_fetch_path),
    }


def get_output_label(latest_dir):
    if not latest_dir:
        return "暂无输出"
    return latest_dir.name if latest_dir.name != "latest" else "latest"


def now_utc_iso():
    return datetime.now(timezone.utc).isoformat()


def parse_iso_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(safe_text(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def format_elapsed(started_at, ended_at=None):
    start = parse_iso_datetime(started_at)
    if not start:
        return "刚刚"
    end = parse_iso_datetime(ended_at) or datetime.now(timezone.utc)
    seconds = max(0, int((end - start).total_seconds()))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}小时{minutes}分钟"
    if minutes:
        return f"{minutes}分钟{seconds}秒"
    return f"{seconds}秒"


def pipeline_state_path(slug):
    return PIPELINE_STATE_DIR / f"{slug}.json"


def pipeline_log_path(slug):
    return PIPELINE_STATE_DIR / f"{slug}.log"


def load_pipeline_job(slug):
    path = pipeline_state_path(slug)
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except json.JSONDecodeError:
        return {}


def save_pipeline_job(slug, state):
    PIPELINE_STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = pipeline_state_path(slug)
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(path)


def read_pipeline_log(slug, limit=6000):
    path = pipeline_log_path(slug)
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-limit:]


def append_pipeline_log(slug, text):
    PIPELINE_STATE_DIR.mkdir(parents=True, exist_ok=True)
    with pipeline_log_path(slug).open("a", encoding="utf-8") as file:
        file.write(text)
        if text and not text.endswith("\n"):
            file.write("\n")


def normalize_pid(pid):
    try:
        value = int(pid)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def is_windows_process_alive(pid):
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    SYNCHRONIZE = 0x00100000
    STILL_ACTIVE = 259
    ERROR_ACCESS_DENIED = 5

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
    if not handle:
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED

    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return True
        return exit_code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def is_process_alive(pid):
    pid = normalize_pid(pid)
    if not pid:
        return False
    if os.name == "nt":
        return is_windows_process_alive(pid)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def detached_process_kwargs():
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags} if flags else {}
    return {"start_new_session": True}


def terminate_process_tree(pid):
    pid = normalize_pid(pid)
    if not pid:
        return False, "进程号无效。"

    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                creationflags=flags,
            )
        except OSError as exc:
            return False, str(exc)
        if result.returncode == 0 or not is_process_alive(pid):
            return True, ""
        detail = (result.stderr or result.stdout or "").strip()
        return False, detail or f"taskkill 返回码 {result.returncode}"

    try:
        os.killpg(pid, signal.SIGTERM)
        return True, ""
    except ProcessLookupError:
        return True, ""
    except PermissionError as exc:
        return False, str(exc)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
            return True, ""
        except ProcessLookupError:
            return True, ""
        except OSError as exc:
            return False, str(exc)


def refresh_pipeline_job_process(slug):
    state = load_pipeline_job(slug)
    if state.get("status") != "running":
        return state
    pid = state.get("pid")
    if not pid:
        state["status"] = "failed"
        state["ended_at"] = now_utc_iso()
        state["message"] = "任务状态缺少进程号。"
        save_pipeline_job(slug, state)
        return state
    if not is_process_alive(pid):
        if not state.get("ended_at"):
            state["status"] = "unknown"
            state["ended_at"] = now_utc_iso()
            state["message"] = "后台进程已结束，结果状态未写回；请查看日志。"
            save_pipeline_job(slug, state)
    return state


def maybe_clear_completed_pipeline_cache(slug, state):
    if state.get("status") == "success" and not state.get("cache_cleared_at"):
        st.cache_data.clear()
        state["cache_cleared_at"] = now_utc_iso()
        save_pipeline_job(slug, state)
    return state


def pipeline_steps(config_path):
    return [
        {
            "label": "联网抓取 arXiv 论文",
            "command": [
                sys.executable,
                "fetch_arxiv.py",
                "--incremental",
                "--summary",
                "--config",
                str(config_path),
            ],
        },
        {
            "label": "调用 DeepSeek 抽取 11 个字段",
            "command": [sys.executable, "generate_cards.py", "--config", str(config_path)],
        },
        {
            "label": "生成聚类、图表与综述",
            "command": [sys.executable, "cluster_analysis.py", "--config", str(config_path)],
        },
        {
            "label": "写入 SQLite 数据库",
            "command": [sys.executable, "database/db_manager.py", "--config", str(config_path)],
        },
    ]


def pipeline_worker_code():
    return r"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


project_root = Path(sys.argv[1])
slug = sys.argv[2]
state_path = Path(sys.argv[3])
log_path = Path(sys.argv[4])


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def read_state():
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_state(update):
    state = read_state()
    state.update(update)
    state["updated_at"] = now_iso()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = state_path.with_suffix(".tmp")
    temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(state_path)


def append_log(text):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as file:
        file.write(text)
        if text and not text.endswith("\n"):
            file.write("\n")


state = read_state()
steps = state.get("steps", [])
env = os.environ.copy()
env["PYTHONUNBUFFERED"] = "1"
env["PYTHONIOENCODING"] = "utf-8"


def update_from_output(line, step_index, label, total_steps, counters):
    stripped = line.strip()
    if not stripped:
        return

    base_progress = (step_index - 1) / max(total_steps, 1)
    step_weight = 1 / max(total_steps, 1)

    if "总计:" in stripped and "跳过:" in stripped:
        match = re.search(r"总计:\s*(\d+)\s*篇[，,]\s*跳过:\s*(\d+)\s*篇", stripped)
        if match:
            total = int(match.group(1))
            skipped = int(match.group(2))
            counters["total"] = total
            counters["skipped"] = skipped
            pending = max(total - skipped, 0)
            write_state(
                {
                    "message": f"字段抽取准备中：共 {total} 篇，跳过已收录 {skipped} 篇，待抽取 {pending} 篇",
                    "sub_progress": round(skipped / max(total, 1), 4),
                    "progress": round(base_progress + step_weight * skipped / max(total, 1), 4),
                }
            )
        return

    item_match = re.match(r"\[(\d+)/(\d+)\]\s*正在处理:\s*(.+)", stripped)
    if item_match:
        current = int(item_match.group(1))
        total = int(item_match.group(2))
        title = item_match.group(3).strip()
        counters["current"] = current
        counters["total"] = total
        write_state(
            {
                "message": f"正在抽取字段：{current}/{total} · {title[:46]}",
                "current_item": title,
                "sub_progress": round(current / max(total, 1), 4),
                "progress": round(base_progress + step_weight * current / max(total, 1), 4),
            }
        )
        return

    if "✅ 成功" in stripped:
        counters["success"] = counters.get("success", 0) + 1
        total = int(counters.get("total") or 0)
        current = int(counters.get("current") or 0)
        if total:
            write_state(
                {
                    "message": f"字段抽取中：已成功 {counters['success']} 篇，当前 {current}/{total}",
                    "sub_progress": round(current / max(total, 1), 4),
                    "progress": round(base_progress + step_weight * current / max(total, 1), 4),
                }
            )
        return

    if "❌ 失败" in stripped:
        counters["failed"] = counters.get("failed", 0) + 1
        write_state({"message": f"单篇字段抽取失败 {counters['failed']} 次，任务会继续处理下一篇。"})
        return

    if "任务完成" in stripped:
        write_state(
            {
                "message": f"{label} 完成",
                "sub_progress": 1.0,
                "progress": round(step_index / max(total_steps, 1), 4),
            }
        )


def run_step(step_index, step, total_steps):
    label = step["label"]
    command = step["command"]
    write_state(
        {
            "status": "running",
            "current_step": step_index,
            "current_label": label,
            "child_pid": None,
            "sub_progress": 0.0,
            "current_item": "",
            "progress": round((step_index - 1) / max(total_steps, 1), 4),
            "message": f"正在执行：{label}",
        }
    )
    append_log(f"\n--- Step {step_index}/{total_steps}: {label} ---")
    append_log("$ " + " ".join(command))

    process = subprocess.Popen(
        command,
        cwd=project_root,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=1,
    )
    write_state({"child_pid": process.pid})
    counters = {}

    try:
        if process.stdout:
            for line in process.stdout:
                append_log(line)
                update_from_output(line, step_index, label, total_steps, counters)
        returncode = process.wait()
    finally:
        write_state({"child_pid": None})

    if returncode != 0:
        latest = read_state()
        if latest.get("status") == "cancelled":
            append_log(f"CANCELLED: {label}")
            sys.exit(130)
        write_state(
            {
                "status": "failed",
                "ended_at": now_iso(),
                "progress": round((step_index - 1) / max(total_steps, 1), 4),
                "message": f"{label} 失败，返回码 {returncode}",
                "returncode": returncode,
            }
        )
        append_log(f"FAILED: {label} exited with {returncode}")
        sys.exit(returncode)

    write_state(
        {
            "message": f"{label} 完成",
            "progress": round(step_index / max(total_steps, 1), 4),
            "sub_progress": 1.0,
        }
    )
    append_log(f"OK: {label}")

try:
    append_log(f"\n===== Pipeline started {now_iso()} =====")
    for index, step in enumerate(steps, start=1):
        run_step(index, step, len(steps))

    write_state(
        {
            "status": "success",
            "ended_at": now_iso(),
            "current_step": len(steps),
            "progress": 1.0,
            "message": "联网更新完成，最新数据已写入当前项目文件夹。",
            "returncode": 0,
        }
    )
    append_log(f"===== Pipeline finished {now_iso()} =====")
except Exception as exc:
    write_state(
        {
            "status": "failed",
            "ended_at": now_iso(),
            "message": f"后台任务异常：{exc}",
            "returncode": -1,
        }
    )
    append_log(f"EXCEPTION: {exc}")
    raise
"""


def stop_pipeline_job(slug):
    state = refresh_pipeline_job_process(slug)
    if state.get("status") != "running":
        return False, "当前没有正在运行的生成任务。"

    pid = state.get("pid")
    state.update(
        {
            "status": "cancelled",
            "ended_at": now_utc_iso(),
            "message": "已终止当前生成任务。",
            "returncode": 130,
        }
    )
    save_pipeline_job(slug, state)

    if pid:
        stopped, error = terminate_process_tree(pid)
        if not stopped:
            append_pipeline_log(slug, f"Stop failed: {error}")
            return False, f"终止失败：{error}"

    append_pipeline_log(slug, "Cancelled by user.")
    return True, "已终止当前生成任务。"


def clear_pipeline_job_files(slug):
    for path in [pipeline_state_path(slug), pipeline_log_path(slug)]:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def remove_project_and_select_next(slug):
    state = refresh_pipeline_job_process(slug)
    if state.get("status") == "running":
        return False, "这个项目正在生成综述，请先终止任务后再删除。", slug
    if slug == DEFAULT_PROJECT_SLUG:
        return False, "默认演示项目不能删除。", slug

    delete_project(slug)
    clear_pipeline_job_files(slug)
    st.cache_data.clear()

    remaining = [project["slug"] for project in list_projects()]
    next_slug = DEFAULT_PROJECT_SLUG if DEFAULT_PROJECT_SLUG in remaining else (remaining[0] if remaining else DEFAULT_PROJECT_SLUG)
    st.session_state.current_project_slug = next_slug
    set_app_state_value("current_project_slug", next_slug)
    st.query_params["project"] = next_slug
    return True, "项目已删除。", next_slug


def start_pipeline_job(slug, api_key, model, config_path, fetch_settings):
    existing = refresh_pipeline_job_process(slug)
    if existing.get("status") == "running":
        return existing, "任务已经在运行。"
    if not api_key:
        return {}, "请输入 DeepSeek API Key 后再启动真实更新。"
    source = fetch_settings.get("source", "arxiv")
    if source == "arxiv" and not fetch_settings.get("terms"):
        return {}, "请至少填写一个 arXiv 搜索关键词。"
    if source == "crossref" and not fetch_settings.get("journal"):
        return {}, "请填写要抓取的期刊名或 ISSN（CrossRef）。"

    PIPELINE_STATE_DIR.mkdir(parents=True, exist_ok=True)
    worker_path = PIPELINE_STATE_DIR / "pipeline_worker.py"
    worker_path.write_text(pipeline_worker_code(), encoding="utf-8")
    pipeline_log_path(slug).write_text("", encoding="utf-8")

    # 构建后台流水线步骤，基于所选数据源
    steps = []
    if source == "arxiv":
        steps.append(
            {
                "label": "联网抓取 arXiv 论文",
                "command": [
                    sys.executable,
                    "fetch_arxiv.py",
                    "--incremental",
                    "--summary",
                    "--config",
                    str(config_path),
                ],
            }
        )
    else:
        try:
            proj_cfg = resolve_project_config(str(config_path))
            raw_out = proj_cfg.get("output", {}).get("raw_papers", "data/papers_raw.json")
        except Exception:
            raw_out = "data/papers_raw.json"
        journal = fetch_settings.get("journal", "")
        rows = str(fetch_settings.get("target_papers", DEFAULT_TARGET_PAPERS))
        steps.append({"label": "联网抓取 CrossRef 期刊", "command": [sys.executable, "fetch_crossref.py", "--journal", journal, "--rows", rows, "--out", raw_out]})

    steps.extend([
        {"label": "调用 DeepSeek 抽取 11 个字段", "command": [sys.executable, "generate_cards.py", "--config", str(config_path)]},
        {"label": "生成聚类、图表与综述", "command": [sys.executable, "cluster_analysis.py", "--config", str(config_path)]},
        {"label": "写入 SQLite 数据库", "command": [sys.executable, "database/db_manager.py", "--config", str(config_path)]},
    ])
    state = {
        "slug": slug,
        "status": "starting",
        "pid": None,
        "model": model,
        "topic": fetch_settings["topic"],
        "lookback_days": fetch_settings["lookback_days"],
        "started_at": now_utc_iso(),
        "updated_at": now_utc_iso(),
        "ended_at": None,
        "current_step": 0,
        "current_label": "准备启动",
        "progress": 0.0,
        "message": "准备启动后台任务...",
        "steps": steps,
        "log_path": str(pipeline_log_path(slug)),
    }
    save_pipeline_job(slug, state)

    env = build_pipeline_env(api_key, model)
    process = subprocess.Popen(
        [sys.executable, str(worker_path), str(PROJECT_ROOT), slug, str(pipeline_state_path(slug)), str(pipeline_log_path(slug))],
        cwd=PROJECT_ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **detached_process_kwargs(),
    )
    state["status"] = "running"
    state["pid"] = process.pid
    state["message"] = "后台任务已启动。"
    save_pipeline_job(slug, state)
    append_pipeline_log(slug, f"Started background pipeline pid={process.pid}")
    return state, ""


def run_command_step(label, command, env=None):
    with st.status(label, expanded=True) as status:
        result = subprocess.run(
            command,
            cwd=PROJECT_ROOT,
            env=env or os.environ.copy(),
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
        )
        if result.stdout:
            st.code(result.stdout[-4000:])
        if result.stderr:
            st.code(result.stderr[-4000:])
        if result.returncode != 0:
            status.update(label=f"{label} 失败", state="error")
            return False
        status.update(label=f"{label} 完成", state="complete")
        return True


def run_demo_refresh(config_path):
    ok = run_command_step(
        "重建本地数据库",
        [sys.executable, "database/db_manager.py", "--config", str(config_path)],
    )
    if ok:
        st.cache_data.clear()
        st.success("当前项目数据已刷新，页面会使用该项目的论文卡片和图表重新渲染。")


def build_pipeline_env(api_key, model):
    env = os.environ.copy()
    env.update(
        {
            "DEEPSEEK_API_KEY": api_key,
            "DEEPSEEK_BASE_URL": DEEPSEEK_BASE_URL,
            "DEEPSEEK_MODEL": model,
            "AIHUBMIX_API_KEY": api_key,
            "AIHUBMIX_BASE_URL": DEEPSEEK_BASE_URL,
            "AIHUBMIX_MODEL": model,
            "REASONING_MODEL": model,
            "PYTHONUNBUFFERED": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    return env


def run_real_pipeline(api_key, model, config_path, fetch_settings):
    if not api_key:
        st.warning("请输入 DeepSeek API Key 后再启动真实更新。")
        return

    source = fetch_settings.get("source", "arxiv")
    if source == "arxiv" and not fetch_settings.get("terms"):
        st.warning("请至少填写一个 arXiv 搜索关键词。")
        return
    if source == "crossref" and not fetch_settings.get("journal"):
        st.warning("请填写要抓取的期刊名或 ISSN（CrossRef）。")
        return

    env = build_pipeline_env(api_key, model)
    st.caption(f"本次联网更新：{fetch_settings['topic']} · 源={source} · 检索近 {fetch_settings['lookback_days']} 天")

    # 根据选定源构建抓取步骤
    steps = []
    if source == "arxiv":
        steps.append(
            (
                "联网抓取 arXiv 论文",
                [
                    sys.executable,
                    "fetch_arxiv.py",
                    "--incremental",
                    "--summary",
                    "--config",
                    str(config_path),
                ],
            )
        )
    else:
        # CrossRef: 将结果写入项目配置的 raw_papers 路径
        try:
            proj_cfg = resolve_project_config(str(config_path))
            raw_out = proj_cfg.get("output", {}).get("raw_papers", "data/papers_raw.json")
        except Exception:
            raw_out = "data/papers_raw.json"
        journal = fetch_settings.get("journal", "")
        rows = str(fetch_settings.get("target_papers", DEFAULT_TARGET_PAPERS))
        steps.append(("联网抓取 CrossRef 期刊", [sys.executable, "fetch_crossref.py", "--journal", journal, "--rows", rows, "--out", raw_out]))

    # 通用后续步骤：生成卡片、分析、写入数据库
    steps.extend([
        ("调用 DeepSeek 抽取 11 个字段", [sys.executable, "generate_cards.py", "--config", str(config_path)]),
        ("生成聚类、图表与综述", [sys.executable, "cluster_analysis.py", "--config", str(config_path)]),
        ("写入 SQLite 数据库", [sys.executable, "database/db_manager.py", "--config", str(config_path)]),
    ])

    progress = st.progress(0)
    for index, (label, command) in enumerate(steps, start=1):
        ok = run_command_step(label, command, env=env)
        progress.progress(index / len(steps))
        if not ok:
            st.error("流水线已停止，请根据上方日志排查。")
            return

    st.cache_data.clear()
    st.success("联网更新完成，最新数据已写入当前项目文件夹。")


def pipeline_status_label(status):
    return {
        "starting": "准备中",
        "running": "生成中",
        "success": "已完成",
        "failed": "失败",
        "unknown": "需检查",
        "cancelled": "已终止",
    }.get(status, "未运行")


def render_pipeline_job_status(slug, job):
    status = job.get("status")
    if not status:
        return

    label = pipeline_status_label(status)
    elapsed = format_elapsed(job.get("started_at"), job.get("ended_at"))
    progress_value = max(0.0, min(float(job.get("progress", 0) or 0), 1.0))
    message = safe_text(job.get("message", "")).strip()
    current_step = int(job.get("current_step", 0) or 0)
    steps = job.get("steps", [])

    if status == "running":
        st.info(f"{label} · {message or '后台任务正在运行'} · 已用时 {elapsed}")
        st.progress(progress_value)
    elif status == "success":
        st.success(f"{label} · {message or '生成完成'} · 用时 {elapsed}")
        st.progress(1.0)
    elif status == "failed":
        st.error(f"{label} · {message or '生成失败'} · 用时 {elapsed}")
        st.progress(progress_value)
    elif status == "unknown":
        st.warning(f"{label} · {message or '后台状态需要检查'} · 已记录 {elapsed}")
        st.progress(progress_value)
    elif status == "cancelled":
        st.warning(f"{label} · {message or '任务已终止'} · 用时 {elapsed}")
        st.progress(progress_value)
    else:
        st.caption(f"{label} · {message}")

    if steps:
        step_lines = []
        for index, step in enumerate(steps, start=1):
            step_label = safe_text(step.get("label", f"步骤 {index}"))
            if status == "success" or index < current_step:
                marker = "完成"
            elif status == "running" and index == current_step:
                marker = "进行中"
            elif status in {"failed", "unknown", "cancelled"} and index == current_step:
                marker = "中断"
            else:
                marker = "等待"
            step_lines.append(f"{index}. {marker} · {step_label}")
        st.markdown("\n".join(step_lines))

    log_tail = read_pipeline_log(slug)
    if log_tail:
        with st.expander("运行日志", expanded=status in {"failed", "unknown"}):
            st.code(log_tail[-6000:])


def open_dialog(name, selected_slug=None):
    st.session_state.active_dialog = name
    if selected_slug:
        st.session_state.active_dialog_slug = selected_slug


def consume_dialog_query_params(selected_slug, available_slugs):
    requested_dialog = st.query_params.get("dialog")
    if requested_dialog not in {"edit", "new", "delete", "settings", "run"}:
        return

    dialog_slug = st.query_params.get("dialog_project") or selected_slug
    if dialog_slug not in available_slugs:
        dialog_slug = selected_slug
    open_dialog(requested_dialog, dialog_slug)
    st.query_params.clear()
    st.query_params["project"] = selected_slug


def close_dialog():
    st.session_state.pop("active_dialog", None)
    st.session_state.pop("active_dialog_slug", None)


def apply_new_project_suggestion(suggestion):
    reset_category_picker_state("new_project_categories_picker")
    st.session_state.new_project_scope = suggestion
    st.session_state.new_project_name = suggestion["project_name"]
    st.session_state.new_project_topic = suggestion["topic"]
    st.session_state.new_project_terms = "\n".join(suggestion["search_terms"])
    st.session_state.new_project_categories = suggestion["categories"]
    st.session_state.new_project_categories_picker = suggestion["categories"]
    st.session_state.new_project_lookback = suggestion["lookback_days"]
    st.session_state.new_project_lookback_picker = suggestion["lookback_days"]
    st.session_state.new_project_scope_applied = True


def apply_edit_scope_suggestion(selected_slug, suggestion):
    reset_category_picker_state(f"edit_categories_{selected_slug}")
    st.session_state[f"edit_terms_{selected_slug}"] = "\n".join(suggestion["search_terms"])
    st.session_state[f"edit_categories_{selected_slug}"] = suggestion["categories"]
    st.session_state[f"edit_lookback_{selected_slug}"] = suggestion["lookback_days"]
    st.session_state[f"edit_scope_note_{selected_slug}"] = safe_text(suggestion.get("scope_notes"), "")
    st.session_state[f"edit_scope_applied_{selected_slug}"] = True


@st.dialog("编辑项目", width="medium", on_dismiss=close_dialog)
def render_project_dialog(selected_slug):
    config = load_project_config(selected_slug)
    defaults = default_fetch_settings(config)
    automation_enabled = bool(config.get("automation", {}).get("enabled", False))
    terms_key = f"edit_terms_{selected_slug}"
    categories_key = f"edit_categories_{selected_slug}"
    lookback_key = f"edit_lookback_{selected_slug}"
    target_key = f"edit_target_papers_{selected_slug}"
    note_key = f"edit_scope_note_{selected_slug}"
    if terms_key not in st.session_state:
        st.session_state[terms_key] = "\n".join(defaults["terms"])
    if categories_key not in st.session_state:
        st.session_state[categories_key] = [
            item for item in defaults["categories"] if item in ARXIV_CATEGORY_OPTIONS
        ]
    if lookback_key not in st.session_state:
        st.session_state[lookback_key] = max(1, min(int(defaults["lookback_days"]), MAX_LOOKBACK_DAYS))
    if target_key not in st.session_state:
        st.session_state[target_key] = max(10, min(int(defaults.get("target_papers", DEFAULT_TARGET_PAPERS)), MAX_TARGET_PAPERS))

    st.markdown("#### 项目范围")
    st.caption("主题可以写得模糊一些，需要时让 AI 重新拆关键词和 arXiv 分类。")
    name_col, topic_col = st.columns([0.9, 1.35])
    project_name = name_col.text_input(
        "项目名称",
        value=config.get("project", {}).get("name", selected_slug),
    )
    topic = topic_col.text_input("主题", value=defaults["topic"])
    if st.button("根据主题重新生成检索方案", icon=":material/auto_awesome:", use_container_width=True):
        if not safe_text(topic).strip():
            st.warning("请先填写主题。")
        else:
            with st.spinner("正在根据主题拆解关键词和分类..."):
                suggestion, source = suggest_project_scope(
                    topic,
                    st.session_state.get("deepseek_api_key", ""),
                    st.session_state.get("console_model", DEFAULT_MODEL),
                )
            apply_edit_scope_suggestion(selected_slug, suggestion)
            st.session_state[f"edit_scope_source_{selected_slug}"] = source

    if st.session_state.get(note_key):
        source = st.session_state.get(f"edit_scope_source_{selected_slug}")
        prefix = "DeepSeek 已生成：" if source == "ai" else "本地规则草案："
        if st.session_state.get(f"edit_scope_applied_{selected_slug}"):
            st.success("检索方案已填入下面的关键词、分类和时间窗口，可继续微调后保存。")
        st.caption(prefix + st.session_state[note_key])

    terms_text = st.text_area(
        "关键词（每行一个）",
        key=terms_key,
        height=115,
    )
    categories = render_category_picker("arXiv 分类", categories_key, defaults["categories"])
    extra_categories = [
        item
        for item in defaults["categories"]
        if item and item not in ARXIV_CATEGORY_OPTIONS
    ]
    range_col, target_col, auto_col = st.columns([1, 1, 1])
    lookback_days = range_col.number_input(
        "检索时间跨度（天）",
        min_value=1,
        max_value=MAX_LOOKBACK_DAYS,
        step=1,
        key=lookback_key,
        help="生成综述时搜索最近 N 天内的新论文；365=近一年，1095=近三年，3650=近十年。已收录论文会自动跳过。",
    )
    target_papers = target_col.number_input(
        "目标新增篇数",
        min_value=10,
        max_value=MAX_TARGET_PAPERS,
        step=10,
        key=target_key,
        help="控制每次联网抓取最多保留多少篇新增论文；数值越大，后续 DeepSeek 抽取越久。",
    )
    automation_enabled = auto_col.toggle(
        "持续自动抓取",
        value=automation_enabled,
        help="开启后表示这个项目允许之后接入定时任务持续更新；当前页面不会因为开启它而立刻联网。",
    )
    if extra_categories:
        st.caption(f"当前项目中的额外分类：{', '.join(extra_categories)}")
    st.caption(f"保存位置：projects/{selected_slug}/project.yaml")

    col1, col2 = st.columns([1, 1])
    if col1.button("保存项目", type="primary", use_container_width=True):
        terms = parse_terms(terms_text)
        if not terms:
            st.warning("请至少填写一个关键词。")
            return
        config["project"]["name"] = safe_text(project_name).strip() or selected_slug
        config["topic"] = safe_text(topic).strip() or defaults["topic"]
        config["arxiv"]["search_terms"] = terms
        config["arxiv"]["categories"] = categories + extra_categories
        config["arxiv"]["target_papers"] = int(target_papers)
        config["incremental"]["lookback_days"] = int(lookback_days)
        config.setdefault("automation", {})
        config["automation"]["enabled"] = bool(automation_enabled)
        save_project_config(selected_slug, config)
        st.cache_data.clear()
        st.session_state.current_project_slug = selected_slug
        close_dialog()
        st.rerun()
    if col2.button("取消", use_container_width=True):
        close_dialog()
        st.rerun()

    st.divider()
    st.markdown("#### 危险区")
    if selected_slug == DEFAULT_PROJECT_SLUG:
        st.caption("默认演示项目受保护，不能删除。")
    else:
        st.caption(f"删除后会移除 `projects/{selected_slug}/` 下的数据、数据库、图表和完整综述。")
        confirm_delete = st.checkbox(
            "我确认删除这个项目及其所有本地产物",
            key=f"delete_confirm_{selected_slug}",
        )
        if st.button(
            "删除项目",
            icon=":material/delete:",
            use_container_width=True,
            disabled=not confirm_delete,
        ):
            ok, message, _next_slug = remove_project_and_select_next(selected_slug)
            if ok:
                st.warning(message)
                close_dialog()
                st.rerun()
            else:
                st.error(message)


@st.dialog("删除项目", width="small", on_dismiss=close_dialog)
def render_delete_project_dialog(selected_slug):
    config = load_project_config(selected_slug)
    project_name = config.get("project", {}).get("name", selected_slug)
    job = refresh_pipeline_job_process(selected_slug)
    job_running = job.get("status") == "running"

    st.markdown("#### 删除项目")
    st.markdown(
        f"""
        <div class="status-line">
          <strong>{html.escape(safe_text(project_name))}</strong><br>
          projects/{html.escape(selected_slug)}
        </div>
        """,
        unsafe_allow_html=True,
    )

    if selected_slug == DEFAULT_PROJECT_SLUG:
        st.warning("默认演示项目受保护，不能删除。")
        if st.button("关闭", use_container_width=True):
            close_dialog()
            st.rerun()
        return

    if job_running:
        st.warning("这个项目正在生成综述。请先在“生成综述”窗口终止任务，或等待任务完成后再删除。")
        if st.button("关闭", use_container_width=True):
            close_dialog()
            st.rerun()
        return

    st.caption("删除后会移除该项目的检索配置、论文数据、数据库、图表和完整综述。这个操作不会删除默认演示项目，也不会删除其他项目。")
    confirm_delete = st.checkbox(
        "我确认删除这个项目及其所有本地产物",
        key=f"delete_dialog_confirm_{selected_slug}",
    )
    delete_col, cancel_col = st.columns([1, 1])
    if delete_col.button(
        "删除项目",
        icon=":material/delete:",
        use_container_width=True,
        disabled=not confirm_delete,
    ):
        ok, message, _next_slug = remove_project_and_select_next(selected_slug)
        if ok:
            st.warning(message)
            close_dialog()
            st.rerun()
        else:
            st.error(message)
    if cancel_col.button("取消", use_container_width=True):
        close_dialog()
        st.rerun()


@st.dialog("新建项目", width="medium", on_dismiss=close_dialog)
def render_new_project_dialog():
    st.markdown("#### 想综述什么？")
    st.caption("可以先只写一个模糊方向，系统会自动拆成 arXiv 英文检索词和分类。")
    if "new_project_categories" not in st.session_state:
        st.session_state.new_project_categories = ["cs.CL", "cs.IR"]
    if "new_project_categories_picker" not in st.session_state:
        st.session_state.new_project_categories_picker = st.session_state.new_project_categories
    if "new_project_lookback" not in st.session_state:
        st.session_state.new_project_lookback = DEFAULT_LOOKBACK_DAYS
    if "new_project_lookback_picker" not in st.session_state:
        st.session_state.new_project_lookback_picker = st.session_state.new_project_lookback
    if "new_project_target_papers" not in st.session_state:
        st.session_state.new_project_target_papers = DEFAULT_TARGET_PAPERS

    brief = st.text_input(
        "研究方向",
        key="new_project_brief",
        placeholder="例如：我想看具身智能里视觉语言动作模型的最新研究",
        on_change=save_transient_value,
        args=("new_project_brief", "new_project_brief_value"),
    )

    suggest_col, clear_col = st.columns([1.25, .75])
    if suggest_col.button("生成检索方案", icon=":material/auto_awesome:", type="primary", use_container_width=True):
        brief_value = safe_text(
            st.session_state.get("new_project_brief_value")
            or st.session_state.get("new_project_brief")
            or brief
        ).strip()
        if not brief_value:
            st.warning("先写一句研究方向，我再帮你拆关键词。")
        else:
            with st.spinner("正在拆解关键词、arXiv 分类和搜索窗口..."):
                suggestion, source = suggest_project_scope(
                    brief_value,
                    st.session_state.get("deepseek_api_key", ""),
                    st.session_state.get("console_model", DEFAULT_MODEL),
                )
            apply_new_project_suggestion(suggestion)
            st.session_state.new_project_scope_source = source
    if clear_col.button("清空草案", icon=":material/delete:", use_container_width=True):
        for key in [
            "new_project_scope",
            "new_project_scope_source",
            "new_project_scope_applied",
            "new_project_name",
            "new_project_topic",
            "new_project_terms",
            "new_project_categories",
            "new_project_categories_picker",
            "new_project_lookback",
            "new_project_lookback_picker",
            "new_project_target_papers",
            "new_project_brief",
            "new_project_brief_value",
        ]:
            st.session_state.pop(key, None)

    suggestion = st.session_state.get("new_project_scope")
    source = st.session_state.get("new_project_scope_source")
    if suggestion:
        source_label = "DeepSeek 已生成" if source == "ai" else "本地规则草案"
        st.markdown(
            f"""
            <div class="status-line">
              <strong>{html.escape(source_label)}：{html.escape(safe_text(suggestion["topic"]))}</strong><br>
              关键词：{html.escape(summarize_terms(suggestion["search_terms"], 3))}<br>
              分类：{html.escape(", ".join(suggestion["categories"]))} · 检索近 {html.escape(safe_text(suggestion["lookback_days"]))} 天
            </div>
            """,
            unsafe_allow_html=True,
        )
        if suggestion.get("scope_notes"):
            st.caption(suggestion["scope_notes"])
        if st.session_state.get("new_project_scope_applied"):
            st.success("检索方案已填入下面的微调字段，可直接创建项目或继续修改。")

    with st.expander("微调检索范围", expanded=bool(suggestion)):
        name_col, topic_col = st.columns([0.9, 1.35])
        new_name = name_col.text_input(
            "项目名称",
            key="new_project_name",
            placeholder="例如 Embodied AI Survey",
        )
        new_topic = topic_col.text_input(
            "综述主题",
            key="new_project_topic",
            placeholder="Vision-Language-Action Models for Embodied AI",
        )
        new_terms = st.text_area(
            "关键词（每行一个）",
            key="new_project_terms",
            placeholder="vision-language-action model\nrobotic manipulation\nembodied artificial intelligence",
            height=105,
        )
        valid_default_categories = [
            item for item in st.session_state.get("new_project_categories_picker", []) if item in ARXIV_CATEGORY_OPTIONS
        ]
        if "new_project_categories_picker" not in st.session_state:
            st.session_state.new_project_categories_picker = valid_default_categories or ["cs.CL", "cs.IR"]
        new_categories = render_category_picker(
            "arXiv 分类",
            "new_project_categories_picker",
            st.session_state.get("new_project_categories_picker", []),
        )
        range_col, target_col, auto_col = st.columns([1, 1, 1])
        if "new_project_lookback_picker" not in st.session_state:
            st.session_state.new_project_lookback_picker = max(1, min(int(st.session_state.get("new_project_lookback", DEFAULT_LOOKBACK_DAYS)), MAX_LOOKBACK_DAYS))
        new_lookback = range_col.number_input(
            "检索时间跨度（天）",
            min_value=1,
            max_value=MAX_LOOKBACK_DAYS,
            step=1,
            key="new_project_lookback_picker",
            help="生成综述时搜索最近 N 天内的新论文；365=近一年，1095=近三年，3650=近十年。已收录论文会自动跳过。",
        )
        new_target_papers = target_col.number_input(
            "目标新增篇数",
            min_value=10,
            max_value=MAX_TARGET_PAPERS,
            step=10,
            key="new_project_target_papers",
            help="控制每次联网抓取最多保留多少篇新增论文；数值越大，后续 DeepSeek 抽取越久。",
        )
        new_automation_enabled = auto_col.toggle(
            "持续自动抓取",
            value=False,
            key="new_project_automation_enabled",
            help="先保存为项目偏好；页面不会自动联网运行。",
        )

    col1, col2 = st.columns([1, 1])
    create_label = "创建项目" if suggestion else "用这个方向创建项目"
    if col1.button(create_label, type="primary", icon=":material/add_circle:", use_container_width=True):
        terms = parse_terms(new_terms)
        brief_value = safe_text(
            st.session_state.get("new_project_brief_value")
            or st.session_state.get("new_project_brief")
            or brief
        ).strip()
        if (not terms or not safe_text(new_name).strip()) and brief_value:
            suggestion, source = suggest_project_scope(
                brief_value,
                st.session_state.get("deepseek_api_key", ""),
                st.session_state.get("console_model", DEFAULT_MODEL),
            )
            st.session_state.new_project_scope = suggestion
            st.session_state.new_project_scope_source = source
            if not safe_text(new_name).strip():
                new_name = suggestion["project_name"]
            if not safe_text(new_topic).strip():
                new_topic = suggestion["topic"]
            if not terms:
                terms = suggestion["search_terms"]
            if not new_categories:
                new_categories = suggestion["categories"]
            if not new_lookback:
                new_lookback = suggestion["lookback_days"]
        if not safe_text(new_name).strip():
            st.warning("请填写项目名称，或先用一句话生成检索方案。")
            return
        if not terms:
            st.warning("请至少填写一个关键词，或先让 AI 生成检索方案。")
            return
        new_slug = create_project(
            name=safe_text(new_name).strip(),
            topic=safe_text(new_topic).strip() or safe_text(new_name).strip(),
            terms=terms,
            categories=new_categories or ["cs.CL", "cs.IR"],
            lookback_days=int(new_lookback),
            model=DEFAULT_MODEL,
        )
        new_config = load_project_config(new_slug)
        new_config.setdefault("arxiv", {})
        new_config["arxiv"]["target_papers"] = int(new_target_papers)
        new_config.setdefault("automation", {})
        new_config["automation"]["enabled"] = bool(new_automation_enabled)
        save_project_config(new_slug, new_config)
        st.session_state.current_project_slug = new_slug
        set_app_state_value("current_project_slug", new_slug)
        set_app_state_value("active_page", "概览")
        for key in [
            "new_project_scope",
            "new_project_scope_source",
            "new_project_scope_applied",
            "new_project_name",
            "new_project_topic",
            "new_project_terms",
            "new_project_categories",
            "new_project_categories_picker",
            "new_project_lookback",
            "new_project_lookback_picker",
            "new_project_target_papers",
            "new_project_brief",
            "new_project_brief_value",
        ]:
            st.session_state.pop(key, None)
        st.cache_data.clear()
        close_dialog()
        st.rerun()
    if col2.button("取消", use_container_width=True):
        close_dialog()
        st.rerun()


@st.dialog("控制台设置", width="small", on_dismiss=close_dialog)
def render_console_dialog(selected_slug, config_path, fetch_settings):
    model_default = st.session_state.get("console_model", DEFAULT_MODEL)
    model_index = MODEL_OPTIONS.index(model_default) if model_default in MODEL_OPTIONS else 0
    theme_value = st.session_state.get("theme_preference", "system")
    theme_label = THEME_LABEL_BY_VALUE.get(theme_value, "跟随系统")
    theme_index = THEME_OPTIONS.index(theme_label) if theme_label in THEME_OPTIONS else 0

    st.markdown("#### 显示")
    theme_label = st.selectbox("主题模式", THEME_OPTIONS, index=theme_index)

    st.markdown("#### DeepSeek")
    st.caption("API Key 和默认模型保存为本机全局应用设置，不写入任何项目配置。")
    api_key = st.text_input(
        "DeepSeek API Key",
        value=st.session_state.get("deepseek_api_key", ""),
        type="password",
        placeholder="sk-...",
    )
    model = st.selectbox("分析模型", MODEL_OPTIONS, index=model_index)

    if st.button("保存全局设置", type="primary", use_container_width=True):
        st.session_state.theme_preference = THEME_VALUE_BY_LABEL.get(theme_label, "system")
        st.session_state.deepseek_api_key = api_key
        st.session_state.console_model = model
        state = st.session_state.setdefault("app_state", load_app_state())
        state["theme_preference"] = st.session_state.theme_preference
        state["deepseek_api_key"] = api_key
        state["console_model"] = model
        save_app_state(state)
        st.success("全局设置已保存，刷新页面后仍会保留。")
        close_dialog()
        st.rerun()

    st.caption("论文搜索与综述生成入口在页面标题右侧。")


@st.dialog("自动搜索并生成综述", width="small", on_dismiss=close_dialog)
def render_run_dialog(selected_slug, config, config_path, fetch_settings):
    model = st.session_state.get("console_model", DEFAULT_MODEL)
    api_key = st.session_state.get("deepseek_api_key", "")
    automation_enabled = bool(config.get("automation", {}).get("enabled", False))
    job = maybe_clear_completed_pipeline_cache(selected_slug, refresh_pipeline_job_process(selected_slug))
    job_running = job.get("status") == "running"

    st.markdown("#### 一键生成")
    st.markdown(
        f"""
        <div class="status-line">
          <strong>{html.escape(safe_text(fetch_settings["topic"]))}</strong><br>
          项目：projects/{html.escape(selected_slug)} ·
          检索近 {html.escape(safe_text(fetch_settings["lookback_days"]))} 天 ·
          目标 {html.escape(safe_text(fetch_settings.get("target_papers", DEFAULT_TARGET_PAPERS)))} 篇 ·
          {html.escape(model)}
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption("选择数据源后会联网抓取论文，跳过已收录论文，调用 DeepSeek 抽取字段，并重新生成图表与完整综述。")

    # 数据源选择（arXiv / CrossRef）
    source_options = ["arxiv", "crossref"]
    source_index = source_options.index(fetch_settings.get("source", "arxiv")) if fetch_settings.get("source", "arxiv") in source_options else 0
    source = st.selectbox("数据源", source_options, index=source_index)
    fetch_settings["source"] = source
    if source == "crossref":
        journal_val = fetch_settings.get("journal", "")
        journal_input = st.text_input("期刊名或 ISSN（CrossRef）", value=journal_val, placeholder="e.g. Nature or 2049-3630")
        fetch_settings["journal"] = journal_input.strip()

    if not api_key:
        st.warning("请先在“控制台设置”里填写 DeepSeek API Key。")

    if job:
        render_pipeline_job_status(selected_slug, job)

    start_label = "正在生成" if job_running else ("重新生成" if job.get("status") in {"success", "failed", "unknown", "cancelled"} else "开始生成")
    if st.button(
        start_label,
        type="primary",
        icon=":material/play_arrow:" if not job_running else ":material/hourglass_top:",
        use_container_width=True,
        disabled=(not api_key or job_running),
    ):
        job, error = start_pipeline_job(selected_slug, api_key, model, config_path, fetch_settings)
        if error:
            st.warning(error)
        else:
            st.success("后台生成任务已启动。关闭弹窗或刷新页面后，再点“生成综述”仍可查看进度。")
            st.rerun()

    if job_running:
        if st.button("终止当前任务", icon=":material/stop_circle:", use_container_width=True):
            ok, message = stop_pipeline_job(selected_slug)
            if ok:
                st.warning(message)
            else:
                st.error(message)
            st.rerun()
        st.caption("可以关闭这个窗口继续浏览；任务状态会保留在本机，重新打开这里即可查看进度。")
        time.sleep(4)
        st.rerun()

    st.caption(
        "持续自动抓取：已开启。之后接入定时任务时，这个项目会被纳入自动更新。"
        if automation_enabled
        else "持续自动抓取：未开启；需要持续跟踪时可在“编辑当前项目”中打开。"
    )


def render_sidebar():
    projects = list_projects()
    if not projects:
        ensure_default_project()
        projects = list_projects()

    available_slugs = [project["slug"] for project in projects]
    query_project = st.query_params.get("project")
    if query_project in available_slugs:
        st.session_state.current_project_slug = query_project
        set_app_state_value("current_project_slug", query_project)

    if "current_project_slug" not in st.session_state:
        st.session_state.current_project_slug = (
            DEFAULT_PROJECT_SLUG if DEFAULT_PROJECT_SLUG in available_slugs else projects[0]["slug"]
        )
    if st.session_state.current_project_slug not in available_slugs:
        st.session_state.current_project_slug = (
            DEFAULT_PROJECT_SLUG if DEFAULT_PROJECT_SLUG in available_slugs else available_slugs[0]
        )
        set_app_state_value("current_project_slug", st.session_state.current_project_slug)

    selected_slug = st.session_state.current_project_slug
    consume_dialog_query_params(selected_slug, available_slugs)

    config = load_project_config(selected_slug)
    fetch_settings = default_fetch_settings(config)
    fetch_settings["lookback_days"] = int(fetch_settings["lookback_days"])
    config_path = project_config_path(selected_slug)
    paths = resolve_app_paths(selected_slug)
    sidebar_status = load_pipeline_status(
        str(paths["raw_path"]),
        str(paths["cards_path"]),
        str(paths["db_path"]),
        str(paths["last_fetch_path"]),
    )
    selected_name = config.get("project", {}).get("name", selected_slug)
    term_summary = summarize_terms(fetch_settings["terms"], 2)
    category_summary = ", ".join(fetch_settings["categories"][:2]) if fetch_settings["categories"] else "不限分类"
    if len(fetch_settings["categories"]) > 2:
        category_summary += f" 等 {len(fetch_settings['categories'])} 类"
    auto_label = "持续抓取开" if config.get("automation", {}).get("enabled", False) else "按需生成"

    project_links = []
    for project in projects:
        slug = project["slug"]
        cfg = project["config"]
        name = cfg.get("project", {}).get("name", slug)
        topic = safe_text(cfg.get("topic", "")).strip()
        active_class = " side-project-active" if slug == selected_slug else ""
        project_links.append(
            f"""
            <a class="side-project-link" href="{app_link({"project": slug})}" target="_self" title="{html.escape(topic or name)}">
              <div class="side-project{active_class}">
                <div class="side-project-icon">▱</div>
                <div>
                  <div class="side-project-title">{html.escape(name)}</div>
                  <div class="side-project-meta">{html.escape(topic or slug)}</div>
                </div>
              </div>
            </a>
            """
        )

    edit_href = app_link({"project": selected_slug, "dialog": "edit", "dialog_project": selected_slug})
    delete_disabled = selected_slug == DEFAULT_PROJECT_SLUG
    delete_href = "#" if delete_disabled else app_link({"project": selected_slug, "dialog": "delete", "dialog_project": selected_slug})
    delete_class = "side-mini-action side-mini-action-disabled" if delete_disabled else "side-mini-action"

    with st.sidebar:
        st.markdown(
            f"""
            <div class="side-shell">
              <div class="side-brand">
                <div class="side-brand-mark">AI</div>
                <div>
                  <div class="side-brand-title">自动综述</div>
                  <div class="side-brand-subtitle">{html.escape(safe_text(st.session_state.get("console_model", DEFAULT_MODEL)))}</div>
                </div>
              </div>

              <div class="side-primary-actions">
                <a class="side-link" href="{app_link({"project": selected_slug, "dialog": "new", "dialog_project": selected_slug})}" target="_self">
                  <span class="side-link-icon">＋</span><span>新建项目</span>
                </a>
                <a class="side-link" href="{app_link({"project": selected_slug, "dialog": "settings", "dialog_project": selected_slug})}" target="_self">
                  <span class="side-link-icon">⚙</span><span>控制台设置</span>
                </a>
              </div>

              <div class="side-section-label">项目</div>
              <div class="side-projects">
                {"".join(project_links)}
              </div>

              <div class="side-bottom">
                <div class="side-current">
                  <div class="side-current-title">{html.escape(safe_text(selected_name))}</div>
                  <div class="side-current-line">{html.escape(term_summary)} · {html.escape(category_summary)}</div>
                  <div class="side-current-line">{sidebar_status["card_count"]} 篇结构化 · 检索近 {html.escape(safe_text(fetch_settings["lookback_days"]))} 天 · {html.escape(auto_label)}</div>
                </div>
                <div class="side-bottom-actions">
                  <a class="side-mini-action" href="{edit_href}" target="_self">编辑</a>
                  <a class="{delete_class}" href="{delete_href}" target="_self">删除</a>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    return selected_slug, config, fetch_settings, paths


def metric_percent(value):
    return f"{value:.0%}" if pd.notna(value) else "0%"


def summarize_terms(terms, limit=4):
    if not terms:
        return "未配置"
    visible = [safe_text(term) for term in terms[:limit]]
    suffix = f" 等 {len(terms)} 个关键词" if len(terms) > limit else ""
    return "、".join(visible) + suffix


def app_link(params):
    query = "&".join(f"{key}={quote(safe_text(value), safe='')}" for key, value in params.items())
    return f"?{query}" if query else "?"


def color_scheme():
    preference = st.session_state.get("theme_preference", "system")
    if preference == "system":
        try:
            preference = (st.context.theme or {}).get("type") or "light"
        except Exception:
            preference = "light"
    if preference == "dark":
        return {
            "ink": "#f1f0eb",
            "muted": "#a7a39a",
            "line": "#363832",
            "accent": "#7bc0a7",
            "accent2": "#ddb56f",
            "accent3": "#ee9b9b",
            "grid": "#363832",
        }
    return {
        "ink": "#1f1f1d",
        "muted": "#787774",
        "line": "#e8e5df",
        "accent": "#2f6f5e",
        "accent2": "#946a24",
        "accent3": "#9b3b3b",
        "grid": "#e8e5df",
    }


def chart_theme(chart, height=220):
    colors = color_scheme()
    return (
        chart.properties(height=height)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=colors["muted"],
            titleColor=colors["muted"],
            gridColor=colors["grid"],
            domainColor=colors["line"],
            tickColor=colors["line"],
            labelFont="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
            titleFont="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
        )
        .configure_legend(
            labelColor=colors["muted"],
            titleColor=colors["muted"],
            labelFont="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
            titleFont="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
        )
        .configure_title(
            color=colors["ink"],
            font="PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif",
        )
    )


def render_overview_chart_cards(df, latest_dir):
    trend_payload = load_trend_payload(latest_dir)
    colors = color_scheme()

    chart_col1, chart_col2 = st.columns(2)
    with chart_col1:
        st.markdown('<div class="chart-heading">年度收录趋势</div>', unsafe_allow_html=True)
        yearly_total = trend_payload.get("summary", {}).get("yearly_total", {})
        if yearly_total:
            chart_df = pd.DataFrame(
                [{"年份": str(year), "论文数": count} for year, count in sorted(yearly_total.items())]
            )
            chart = (
                alt.Chart(chart_df)
                .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color=colors["accent"])
                .encode(
                    x=alt.X("年份:N", title=None),
                    y=alt.Y("论文数:Q", title=None),
                    tooltip=["年份", "论文数"],
                )
            )
            st.altair_chart(chart_theme(chart, height=205), use_container_width=True)
        else:
            st.info("暂无年度趋势。")

    with chart_col2:
        st.markdown('<div class="chart-heading">主要研究方向 / 应用领域</div>', unsafe_allow_html=True)
        if not df.empty and "best_fit_category" in df:
            top_categories = (
                df["best_fit_category"]
                .replace("", pd.NA)
                .dropna()
                .value_counts()
                .head(6)
            )
            if not top_categories.empty:
                max_count = max(int(top_categories.max()), 1)
                rows = []
                for category, count in top_categories.items():
                    width = max(8, min(100, int(count) / max_count * 100))
                    rows.append(
                        (
                            '<div class="category-bar-row">'
                            f'<div class="category-bar-label">{html.escape(safe_text(category))}</div>'
                            '<div class="category-bar-track">'
                            f'<div class="category-bar-fill" style="width: {width}%"></div>'
                            '</div>'
                            f'<div class="category-bar-count">{int(count)}</div>'
                            '</div>'
                        )
                    )
                st.markdown(
                    f'<div class="category-bars">{"".join(rows)}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.info("暂无领域统计。")
        else:
            st.info("暂无领域统计。")


def render_data_status(status, config_path):
    with st.expander("数据处理详情", expanded=False):
        s1, s2, s3, s4, s5 = st.columns(5)
        s1.metric("原始论文", f"{status['raw_count']} 篇")
        s2.metric("结构化卡片", f"{status['card_count']} 篇")
        s3.metric("SQLite 入库", f"{status['db_count']} 篇")
        s4.metric("待抽取", f"{status['pending_count']} 篇")
        s5.metric("最近抓取", status["last_fetch"])
        st.caption("这里用于检查本地文件和数据库是否同步；日常阅读看上方概览即可。")
        if st.button("刷新本地展示", icon=":material/refresh:", use_container_width=True):
            run_demo_refresh(config_path)


def render_overview(df, latest_dir, future_data, fetch_settings, status, project_config, config_path):
    high_quality_count = int((df["confidence_level"] >= 0.8).sum()) if not df.empty else 0
    gap_count = len(future_data.get("research_gaps", []))
    project_name = project_config.get("project", {}).get("name", "当前项目")
    topic = project_config.get("topic", fetch_settings.get("topic", ""))
    terms_summary = summarize_terms(fetch_settings.get("terms", []), 4)
    category_summary = ", ".join(fetch_settings.get("categories", [])) or "不限分类"
    sync_label = "已同步" if status["card_count"] == status["db_count"] and status["pending_count"] == 0 else "需刷新"
    render_legacy_extraction_notice(df, project_config)

    st.markdown(
        f"""
        <div class="overview-scope">
          <div class="eyebrow">{html.escape(safe_text(project_name))}</div>
          <div class="hero-title">{html.escape(safe_text(topic) or "自动化综述后台")}</div>
          <div class="hero-copy">当前项目的检索范围、数据状态与趋势速览。</div>
          <div class="scope-list">
            <div class="scope-item">
              <div class="scope-label">关键词</div>
              <div class="scope-value">{html.escape(terms_summary)}</div>
            </div>
            <div class="scope-item">
              <div class="scope-label">arXiv 分类</div>
              <div class="scope-value">{html.escape(category_summary)}</div>
            </div>
            <div class="scope-item">
              <div class="scope-label">联网搜索窗口</div>
              <div class="scope-value">检索近 {html.escape(safe_text(fetch_settings.get("lookback_days", 7)))} 天 · 目标 {html.escape(safe_text(fetch_settings.get("target_papers", DEFAULT_TARGET_PAPERS)))} 篇新增论文</div>
            </div>
            <div class="scope-item">
              <div class="scope-label">本地数据</div>
              <div class="scope-value">{html.escape(sync_label)} · 最近抓取 {html.escape(safe_text(status["last_fetch"]))}</div>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
        <div class="overview-stats">
          <div class="overview-stat">
            <div class="overview-stat-label">收录论文</div>
            <div class="overview-stat-value">{len(df)} 篇</div>
          </div>
          <div class="overview-stat">
            <div class="overview-stat-label">最新论文</div>
            <div class="overview-stat-value">{html.escape(safe_text(status["latest_paper"]))}</div>
          </div>
          <div class="overview-stat">
            <div class="overview-stat-label">高质量卡片</div>
            <div class="overview-stat-value">{high_quality_count} 篇</div>
          </div>
          <div class="overview-stat">
            <div class="overview-stat-label">研究空白</div>
            <div class="overview-stat-value">{gap_count} 个</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    render_overview_chart_cards(df, latest_dir)
    if status["card_count"] == 0:
        st.markdown(
            """
            <div class="status-line">
              <strong>这个项目还没有论文数据。</strong><br>
              检索范围已经保存，可以点击页面右上角“生成综述”开始抓取论文、抽取结构化卡片并生成完整综述。
            </div>
            """,
            unsafe_allow_html=True,
        )
    render_data_status(status, config_path)


def render_field(label, value):
    st.markdown(
        f"""
        <div class="field-label">{html.escape(label)}</div>
        <div class="field-value">{html.escape(safe_text(value, "暂无"))}</div>
        """,
        unsafe_allow_html=True,
    )


def bibtex_for(row):
    arxiv_id = safe_text(row.get("arxiv_id")).strip()
    clean_id = re.sub(r"v\d+$", "", arxiv_id) if arxiv_id else "paper"
    first_author = safe_text(row.get("authors")).split(";")[0].split(",")[0].strip() or "author"
    year = safe_text(row.get("year")) if safe_text(row.get("year")) != "nan" else ""
    key_author = re.sub(r"[^A-Za-z0-9]+", "", first_author.split()[-1] if first_author else "paper")
    key = f"{key_author}{year or 'RAG'}{clean_id.replace('.', '')}"
    return (
        f"@article{{{key},\n"
        f"  title = {{{safe_text(row.get('title'))}}},\n"
        f"  author = {{{safe_text(row.get('authors'))}}},\n"
        f"  year = {{{year}}},\n"
        f"  eprint = {{{clean_id}}},\n"
        f"  archivePrefix = {{arXiv}},\n"
        f"  url = {{{safe_text(row.get('arxiv_url'))}}}\n"
        f"}}"
    )


def render_method_field(label, value, wide=False):
    class_name = "method-field method-field-wide" if wide else "method-field"
    return (
        f'<div class="{class_name}">'
        f'<div class="method-label">{html.escape(label)}</div>'
        f'<div class="method-value">{html.escape(safe_text(value, "暂无") or "暂无")}</div>'
        f"</div>"
    )


def render_method_card(row):
    title = safe_text(row.get("Title"), "未命名论文")
    meta_items = [
        safe_text(row.get("Year")).replace(".0", ""),
        safe_text(row.get("Category")),
        f"复杂度 {safe_text(row.get('Complexity'))}" if safe_text(row.get("Complexity")) else "",
        f"置信度 {float(row.get('Confidence', 0)):.2f}" if safe_text(row.get("Confidence")) else "",
    ]
    meta = " · ".join(item for item in meta_items if item and item != "nan")
    fields = [
        render_method_field("方法", row.get("Method"), wide=True),
        render_method_field("数据集 / 场景", row.get("Scenario")),
        render_method_field("创新类型", row.get("InnovationType")),
        render_method_field("结果亮点", row.get("Pros"), wide=True),
        render_method_field("局限性", row.get("Cons"), wide=True),
    ]
    return (
        '<div class="method-card">'
        f'<div class="method-card-title">{html.escape(title)}</div>'
        f'<div class="method-card-meta">{html.escape(meta)}</div>'
        f'<div class="method-grid">{"".join(fields)}</div>'
        "</div>"
    )


def truncate_text(value, limit=120):
    text = re.sub(r"\s+", " ", safe_text(value, "暂无")).strip() or "暂无"
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def extract_metric_clues(row):
    text = " ".join(
        safe_text(row.get(column), "")
        for column in ["Pros", "Scenario", "Method"]
        if safe_text(row.get(column), "")
    )
    patterns = [
        r"\b(?:NDCG|Hit|Recall|Precision|F1|EM|MRR|MAP|AUC|BLEU|ROUGE|accuracy|准确率)@?\d*(?:\s*[=:]\s*)?\d+(?:\.\d+)?%?",
        r"\d+(?:\.\d+)?\s*%",
        r"\d+(?:\.\d+)?\s*(?:个百分点|倍)",
    ]
    clues = []
    for pattern in patterns:
        clues.extend(re.findall(pattern, text, flags=re.IGNORECASE))
    cleaned = []
    for clue in clues:
        clue = safe_text(clue).strip()
        if clue and clue not in cleaned:
            cleaned.append(clue)
    return "、".join(cleaned[:4]) or "未明确报告"


def render_method_brief(row):
    title = safe_text(row.get("Title"), "未命名论文")
    meta_items = [
        safe_text(row.get("Year")).replace(".0", ""),
        safe_text(row.get("Category")),
        safe_text(row.get("Complexity")),
        f"{float(row.get('Confidence', 0)):.2f}" if safe_text(row.get("Confidence")) else "",
    ]
    meta = " · ".join(item for item in meta_items if item and item != "nan")
    method = truncate_text(row.get("Method"), 116)
    scenario = truncate_text(row.get("Scenario"), 88)
    metric_clues = extract_metric_clues(row)
    pros = truncate_text(row.get("Pros"), 96)
    return (
        '<div class="method-brief">'
        f'<div class="method-brief-title">{html.escape(title)}</div>'
        f'<div class="method-brief-meta">{html.escape(meta)}</div>'
        '<div class="method-brief-grid">'
        '<div>'
        '<div class="method-brief-label">方法</div>'
        f'<div class="method-brief-value">{html.escape(method)}</div>'
        '</div>'
        '<div>'
        '<div class="method-brief-label">数据集 / 场景</div>'
        f'<div class="method-brief-value">{html.escape(scenario)}</div>'
        '</div>'
        '<div>'
        '<div class="method-brief-label">指标 / 结果</div>'
        f'<div class="method-brief-value">{html.escape(metric_clues)}</div>'
        '</div>'
        '<div class="method-field-wide">'
        '<div class="method-brief-label">一句话结论</div>'
        f'<div class="method-brief-value">{html.escape(pros)}</div>'
        '</div>'
        '</div>'
        '</div>'
    )


def render_explorer(df, project_config=None):
    st.markdown('<div class="section-title">文献探索器</div>', unsafe_allow_html=True)
    if df.empty:
        st.info("暂无论文数据。")
        return
    if project_config:
        render_legacy_extraction_notice(df, project_config)

    categories = sorted([item for item in df["best_fit_category"].dropna().unique() if safe_text(item).strip()])
    search_col, sort_col, limit_col = st.columns([1.6, 1.05, .75])
    query_key = ensure_widget_value("explorer_query", "")
    sort_key = ensure_widget_value("explorer_sort", "置信度优先", ["置信度优先", "最新优先", "标题 A-Z"])
    limit_key = ensure_widget_value("explorer_limit", 30)
    confidence_key = ensure_widget_value("explorer_confidence", 0.8)
    query = search_col.text_input(
        "标题关键词",
        placeholder="例如 Navigation / Manipulation / Benchmark",
        key=query_key,
        on_change=save_widget_value,
        args=("explorer_query",),
    )
    sort_mode = sort_col.selectbox(
        "排序",
        ["置信度优先", "最新优先", "标题 A-Z"],
        key=sort_key,
        on_change=save_widget_value,
        args=("explorer_sort",),
    )
    limit = limit_col.number_input(
        "显示数量",
        min_value=10,
        max_value=150,
        step=10,
        key=limit_key,
        on_change=save_widget_value,
        args=("explorer_limit",),
    )

    min_conf = st.slider(
        "最低置信度",
        min_value=0.0,
        max_value=1.0,
        step=0.01,
        key=confidence_key,
        on_change=save_widget_value,
        args=("explorer_confidence",),
    )
    preset_label = QUALITY_PRESETS.get(round(min_conf, 2))
    if preset_label:
        st.caption(f"当前档位：{preset_label} ≥{min_conf:.2f}")
    else:
        st.caption(f"当前筛选：置信度 ≥{min_conf:.2f}")

    show_all_categories = True
    visible_categories = categories
    if len(categories) > 8:
        show_key = ensure_widget_value("explorer_show_all_categories", False)
        show_all_categories = st.toggle(
            "显示全部研究方向",
            key=show_key,
            on_change=save_widget_value,
            args=("explorer_show_all_categories",),
        )
        visible_categories = categories if show_all_categories else categories[:8]

    selected_categories = []
    if visible_categories:
        category_options = ["全部"] + visible_categories
        default_pills = get_filter_value("explorer_categories", ["全部"])
        if not isinstance(default_pills, list) or not set(default_pills).issubset(set(category_options)):
            default_pills = ["全部"]
        pills_key = widget_key("explorer_categories")
        if pills_key not in st.session_state:
            st.session_state[pills_key] = default_pills
        selected_pills = st.pills(
            "研究方向 / 应用领域",
            category_options,
            selection_mode="multi",
            key=pills_key,
            on_change=save_widget_value,
            args=("explorer_categories",),
            width="stretch",
        )
        if selected_pills and "全部" not in selected_pills:
            selected_categories = selected_pills

    filtered = df[df["confidence_level"] >= min_conf].copy()
    if query:
        filtered = filtered[filtered["title"].str.contains(query, case=False, na=False)]
    if selected_categories:
        filtered = filtered[filtered["best_fit_category"].isin(selected_categories)]

    if sort_mode == "最新优先":
        filtered = filtered.sort_values(["year", "confidence_level"], ascending=[False, False], na_position="last")
    elif sort_mode == "标题 A-Z":
        filtered = filtered.sort_values("title", ascending=True, na_position="last")
    else:
        filtered = filtered.sort_values(["confidence_level", "year"], ascending=[False, False], na_position="last")

    confidence_summary = (
        df["confidence_level"]
        .round(2)
        .value_counts()
        .sort_index()
        .rename(lambda value: f"{value:.2f}")
        .to_dict()
    )
    st.caption(f"匹配 {len(filtered)} 篇论文，当前展示前 {min(int(limit), len(filtered))} 篇。")
    with st.expander("置信度分布", expanded=False):
        st.write(confidence_summary)
        st.caption("用于快速判断当前筛选会保留哪些质量档位。")

    for _, row in filtered.head(int(limit)).iterrows():
        label, label_class = quality_label(row.get("confidence_level"))
        innovations = split_tags(row.get("innovation_type"))
        meta = " · ".join(
            item
            for item in [
                safe_text(row.get("best_fit_category")),
                safe_text(row.get("year")).replace(".0", ""),
                safe_text(row.get("arxiv_id")),
            ]
            if item and item != "nan"
        )
        with st.expander(safe_text(row.get("title")), expanded=False):
            st.markdown(
                f"""
                <div class="paper-title">{html.escape(safe_text(row.get("title")))}</div>
                <div class="paper-meta">{html.escape(meta)}</div>
                <div>
                  <span class="pill {label_class}">{label} · {float(row.get("confidence_level", 0)):.2f}</span>
                  {render_pills(innovations)}
                </div>
                """,
                unsafe_allow_html=True,
            )

            col_a, col_b = st.columns([1.1, 1])
            with col_a:
                render_field("原文摘要", row.get("abstract") or "原始数据中暂无摘要。")
                render_field("方法摘要", row.get("method"))
                render_field("结果摘要", row.get("results_summary"))
            with col_b:
                render_field("研究痛点", row.get("problem"))
                render_field("核心想法", row.get("key_idea"))
                render_field("数据集 / 场景", row.get("dataset_or_scenario"))
                render_field("评价指标", row.get("metrics"))
                render_field("局限性", row.get("limitations"))

            link_col1, link_col2 = st.columns(2)
            if safe_text(row.get("arxiv_url")):
                link_col1.link_button("查看 arXiv 页面", safe_text(row.get("arxiv_url")), use_container_width=True)
            if safe_text(row.get("pdf_url")):
                link_col2.link_button("打开 PDF", safe_text(row.get("pdf_url")), use_container_width=True)

            st.markdown("**BibTeX**")
            st.code(bibtex_for(row), language="bibtex")


def render_analysis(df, latest_dir):
    st.markdown('<div class="section-title">技术演进与方法对比</div>', unsafe_allow_html=True)
    comparison = load_comparison(str(latest_dir) if latest_dir else "")
    if comparison.empty:
        fallback_columns = ["best_fit_category", "method", "metrics", "innovation_type", "confidence_level"]
        st.dataframe(df[fallback_columns], width="stretch")
        return

    analysis_view_default = get_filter_value("analysis_view", "方法速览")
    if analysis_view_default not in ANALYSIS_VIEWS:
        analysis_view_default = "方法速览"
    analysis_view = st.segmented_control(
        "技术分析视图",
        ANALYSIS_VIEWS,
        default=analysis_view_default,
        key=widget_key("analysis_view"),
        label_visibility="collapsed",
        width="stretch",
    ) or "方法速览"
    if analysis_view != analysis_view_default:
        set_filter_value("analysis_view", analysis_view)

    categories = sorted([safe_text(item) for item in comparison["Category"].dropna().unique() if safe_text(item).strip()])
    complexities = sorted([safe_text(item) for item in comparison["Complexity"].dropna().unique() if safe_text(item).strip()])
    if analysis_view == "方法速览":
        search_col, category_col, complexity_col, limit_col = st.columns([1.25, .8, .58, .42])
        method_query_key = ensure_widget_value("analysis_query", "")
        method_category_options = ["全部"] + categories
        method_complexity_options = ["全部"] + complexities
        method_category_key = ensure_widget_value("analysis_category", "全部", method_category_options)
        method_complexity_key = ensure_widget_value("analysis_complexity", "全部", method_complexity_options)
        method_limit_key = ensure_widget_value("analysis_limit", 12)
        keyword = search_col.text_input(
            "方法 / 数据集 / 指标搜索",
            placeholder="例如 HotpotQA / F1 / graph retrieval",
            key=method_query_key,
            on_change=save_widget_value,
            args=("analysis_query",),
        )
        selected_category = category_col.selectbox(
            "研究方向 / 应用领域",
            method_category_options,
            key=method_category_key,
            on_change=save_widget_value,
            args=("analysis_category",),
        )
        selected_complexity = complexity_col.selectbox(
            "复杂度",
            method_complexity_options,
            key=method_complexity_key,
            on_change=save_widget_value,
            args=("analysis_complexity",),
        )
        card_limit = limit_col.number_input(
            "显示条数",
            min_value=5,
            max_value=50,
            step=5,
            key=method_limit_key,
            on_change=save_widget_value,
            args=("analysis_limit",),
        )

        table = comparison.copy()
        if keyword:
            mask = table.astype(str).apply(lambda col: col.str.contains(keyword, case=False, na=False)).any(axis=1)
            table = table[mask]
        if selected_category != "全部":
            table = table[table["Category"].astype(str) == selected_category]
        if selected_complexity != "全部":
            table = table[table["Complexity"].astype(str) == selected_complexity]

        st.caption(f"匹配 {len(table)} 条方法记录，当前展示前 {min(int(card_limit), len(table))} 条。")
        if table.empty:
            st.info("没有匹配的方法记录。")
        else:
            for _, row in table.head(int(card_limit)).iterrows():
                st.markdown(render_method_brief(row), unsafe_allow_html=True)
                with st.expander("查看完整字段", expanded=False):
                    st.markdown(render_method_card(row), unsafe_allow_html=True)

    elif analysis_view == "趋势图":
        trend_col, area_col = st.columns(2)
        with trend_col:
            render_chart(latest_dir / "category_horizontal.png" if latest_dir else None, caption="领域分布")
        with area_col:
            render_chart(latest_dir / "trend_line.png" if latest_dir else None, caption="Top 方向趋势")

    elif analysis_view == "分类体系":
        taxonomy_path = latest_dir / "taxonomy.md" if latest_dir else None
        taxonomy_text = load_text(taxonomy_path)
        if taxonomy_text:
            st.markdown(taxonomy_text)
        else:
            st.info("暂无分类体系。")

    else:
        st.caption("需要批量排序、复制或导出时使用这张表；日常阅读建议看“方法速览”。")
        st.download_button(
            "下载 comparison.csv",
            data=comparison.to_csv(index=False).encode("utf-8-sig"),
            file_name="comparison.csv",
            mime="text/csv",
            use_container_width=True,
        )
        st.dataframe(comparison, width="stretch", hide_index=True, height=520)


def render_digest(latest_dir, future_data, review_text):
    st.markdown('<div class="section-title">情报简报</div>', unsafe_allow_html=True)
    points = extract_digest_points(review_text, limit=5)
    if points:
        st.markdown("#### 本次综述要点")
        for point in points[:5]:
            cleaned = clean_digest_point(point)
            if cleaned:
                st.markdown(
                    f'<div class="digest-card">{html.escape(cleaned)}</div>',
                    unsafe_allow_html=True,
                )
    else:
        st.info("暂无可提取的简报要点。")

    st.markdown("#### 研究空白")
    gaps = future_data.get("research_gaps", [])
    if not gaps:
        st.info("暂无研究空白数据。")
    for gap in gaps:
        directions = gap.get("future_directions", [])
        st.markdown(
            f"""
            <div class="gap-card">
              <div class="gap-title">{html.escape(safe_text(gap.get("gap"), "研究空白"))}</div>
              <div class="fineprint">{html.escape(safe_text(gap.get("description"), "暂无描述"))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if directions:
            st.markdown(render_pills(directions, "pill-mid"), unsafe_allow_html=True)

    st.caption("完整正文请在“完整综述”页签查看。")


def render_review_markdown(review_text, base_dir, heading_anchors=None):
    image_pattern = re.compile(r"^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$")
    heading_anchors = heading_anchors or {}
    buffer = []

    def flush_buffer():
        if buffer:
            st.markdown("\n".join(buffer))
            buffer.clear()

    for line in review_text.splitlines():
        heading_match = re.match(r"^(#{2,3})\s+(.+?)\s*$", line.strip())
        if heading_match:
            title = clean_digest_point(heading_match.group(2))
            anchor_queue = heading_anchors.get(title)
            if anchor_queue:
                flush_buffer()
                render_anchor(anchor_queue.pop(0))
            buffer.append(line)
            continue

        match = image_pattern.match(line)
        if not match:
            buffer.append(line)
            continue

        flush_buffer()
        caption, target = match.groups()
        if re.match(r"^https?://", target):
            st.markdown(line)
            continue

        image_path = Path(target)
        if not image_path.is_absolute() and base_dir:
            image_path = Path(base_dir) / image_path
        render_chart(image_path, caption=caption or None)

    flush_buffer()


def render_full_review(review_text, latest_dir):
    st.markdown('<div class="section-title">完整综述</div>', unsafe_allow_html=True)
    if not review_text:
        st.info("暂无 review.md。")
        return
    quality = load_review_quality(latest_dir)
    if quality:
        overall = int(round(float(quality.get("overall_score", 0)) * 100))
        coverage = int(round(float(quality.get("citation_coverage", 0)) * 100))
        sources = int(quality.get("cited_sources", 0))
        evidence = int(quality.get("evidence_sources", 0))
        mode_label = "AI 证据综合" if quality.get("generation_mode") == "evidence_synthesis" else "规则化兜底"
        st.markdown(
            f"""
            <div class="quality-grid">
              <div class="quality-cell" style="--score:{overall}%"><div class="quality-label">综述质量</div><div class="quality-value">{overall}</div></div>
              <div class="quality-cell" style="--score:{coverage}%"><div class="quality-label">引用覆盖</div><div class="quality-value">{coverage}%</div></div>
              <div class="quality-cell" style="--score:{min(100, sources * 4)}%"><div class="quality-label">实际引用</div><div class="quality-value">{sources} / {evidence}</div></div>
              <div class="quality-cell" style="--score:100%"><div class="quality-label">生成模式</div><div class="quality-value">{html.escape(mode_label)}</div></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    action_col, meta_col = st.columns([0.28, 0.72], vertical_alignment="center")
    with action_col:
        st.download_button(
            "下载综述 Markdown",
            data=review_text.encode("utf-8"),
            file_name="review.md",
            mime="text/markdown",
            icon=":material/download:",
            width="stretch",
        )
    with meta_col:
        st.caption("正文中的 [P001] 等标记对应文末参考文献，可用于快速追溯论据来源。")
    headings = markdown_heading_toc(review_text)
    render_toc([(item["title"], item["anchor"]) for item in headings])
    anchor_map = {}
    for item in headings:
        anchor_map.setdefault(item["title"], []).append(item["anchor"])
    render_review_markdown(review_text, latest_dir, anchor_map)


def main():
    ensure_default_project()
    initialize_runtime_state()
    inject_theme(st.session_state.theme_preference)
    selected_slug, config, fetch_settings, paths = render_sidebar()

    df = load_papers(
        str(paths["db_path"]),
        str(paths["cards_path"]),
        str(paths["raw_path"]),
    )
    latest_dir = get_latest_output_dir(paths)
    future_data = load_future_directions(latest_dir)
    review_text = load_text(latest_dir / "review.md") if latest_dir else ""
    pipeline_status = load_pipeline_status(
        str(paths["raw_path"]),
        str(paths["cards_path"]),
        str(paths["db_path"]),
        str(paths["last_fetch_path"]),
    )
    current_job = maybe_clear_completed_pipeline_cache(selected_slug, refresh_pipeline_job_process(selected_slug))
    current_job_running = current_job.get("status") == "running"

    title_col, theme_col, action_col = st.columns(
        [1, 0.22, 0.26],
        vertical_alignment="center",
    )
    with title_col:
        st.title(APP_TITLE)
        st.caption(
            f"当前项目：{config.get('project', {}).get('name', selected_slug)} · "
            f"工作区：projects/{selected_slug}"
        )
    with theme_col:
        current_theme = st.session_state.get("theme_preference", "system")
        theme_label = THEME_BUTTON_LABEL.get(current_theme, "系统")
        theme_icon = THEME_BUTTON_ICON.get(current_theme, ":material/routine:")
        if st.button(theme_label, icon=theme_icon, use_container_width=True, help="循环切换：跟随系统 / 浅色 / 深色"):
            next_mode = THEME_CYCLE.get(current_theme, "system")
            st.session_state.theme_preference = next_mode
            set_app_state_value("theme_preference", next_mode)
            st.rerun()
    with action_col:
        action_label = "生成中" if current_job_running else "生成综述"
        action_icon = ":material/hourglass_top:" if current_job_running else ":material/auto_awesome:"
        action_help = "查看后台生成进度" if current_job_running else "自动搜索新论文并生成完整综述"
        if st.button(action_label, type="primary", icon=action_icon, use_container_width=True, help=action_help):
            open_dialog("run", selected_slug)

    active_dialog = st.session_state.get("active_dialog")
    dialog_slug = st.session_state.get("active_dialog_slug", selected_slug)
    if dialog_slug not in [project["slug"] for project in list_projects()]:
        dialog_slug = selected_slug
    if active_dialog == "edit":
        render_project_dialog(dialog_slug)
    elif active_dialog == "new":
        render_new_project_dialog()
    elif active_dialog == "settings":
        render_console_dialog(selected_slug, paths["config_path"], fetch_settings)
    elif active_dialog == "run":
        render_run_dialog(selected_slug, config, paths["config_path"], fetch_settings)
    elif active_dialog == "delete":
        render_delete_project_dialog(dialog_slug)

    active_page_default = st.session_state.get("active_page", "概览")
    if active_page_default not in PAGE_OPTIONS:
        active_page_default = "概览"
    active_page = st.segmented_control(
        "页面",
        PAGE_OPTIONS,
        default=active_page_default,
        key="active_page_selector",
        label_visibility="collapsed",
        width="stretch",
    ) or active_page_default
    if active_page != active_page_default:
        st.session_state.active_page = active_page
        set_app_state_value("active_page", active_page)

    if active_page == "概览":
        render_overview(df, latest_dir, future_data, fetch_settings, pipeline_status, config, paths["config_path"])
    elif active_page == "文献库":
        render_explorer(df, config)
    elif active_page == "技术分析":
        render_analysis(df, latest_dir)
    elif active_page == "情报简报":
        render_digest(latest_dir, future_data, review_text)
    else:
        render_full_review(review_text, latest_dir)


if __name__ == "__main__":
    main()
