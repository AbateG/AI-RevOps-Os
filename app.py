r"""
╔══════════════════════════════════════════════════════════════════════╗
║  AI-RevOps-OS: AI Revenue Operations Operating System              ║
║  Main Entry Point — Page Router & Global Application Frame         ║
║                                                                    ║
║  For:   Pre-Settlement Legal Funding Companies                     ║
║  Stack: Streamlit · SQLite · Plotly · Groq (Llama 3.3 70B)         ║
║  Cost:  \$0.00                                                      ║
║                                                                    ║
║  Responsibilities of this file ("the picture frame"):              ║
║    1. Page configuration (layout, title, favicon)                  ║
║    2. Session state initialization                                 ║
║    3. Database existence check & auto-generation (in-process)      ║
║    4. Page registration & navigation routing                       ║
║    5. Sidebar branding, status indicators, & common widgets        ║
║    6. Custom CSS injection for visual polish                       ║
║    7. Error boundary for graceful failure handling                 ║
╚══════════════════════════════════════════════════════════════════════╝
"""
from __future__ import annotations

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# IMPORTS  (PEP 8: stdlib → third-party → local)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ─── stdlib ───
import html
import logging
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

# ─── third-party ───
import streamlit as st

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# PATH SETUP — Ensure project modules are importable regardless of
# how Streamlit is launched (local, cloud, Docker, etc.)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PROJECT_ROOT: Path = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ─── local ───
from config.settings import (  # noqa: E402  (must follow sys.path mutation)
    COMPANY_NAME,
    COMPANY_TAGLINE,
    COMPANY_INDUSTRY,
    GROQ_API_KEY,
    DB_PATH,
    KPI_TARGETS,
    SALES_REPS_DICTS,
    DB_REGEN_RATE_LIMIT_SECONDS,
    MAX_DB_GEN_ATTEMPTS,
)
from utils.db import db_is_valid  # noqa: E402

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# LOGGING & CONSTANTS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s · %(levelname)s · %(name)s · %(message)s",
)
log = logging.getLogger("ai_revops_os")

# Hard cap on auto-generation attempts per browser session — prevents an
# infinite st.rerun() loop if the generator silently fails to create the DB.
GENERATOR_RELATIVE_PATH: Path = Path("data") / "generate_synthetic_data.py"
DB_PATH_OBJ: Path = Path(DB_PATH)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# SMALL UTILITIES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def esc(value: Any) -> str:
    """HTML-escape any value before injecting into ``unsafe_allow_html`` markup.

    Defense-in-depth against stored-XSS even when the inputs are
    "hard-coded today" — config files change, tomorrow's contributor may
    pull a value from a database, etc.
    """
    return html.escape("" if value is None else str(value), quote=True)


@st.cache_data(ttl=300, show_spinner=False)  # Cache for 5 minutes
def db_size_mb() -> float:
    """Return the current DB size in MB, or 0.0 if it doesn't exist."""
    try:
        return DB_PATH_OBJ.stat().st_size / (1024 * 1024)
    except OSError:
        return 0.0


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 1: PAGE CONFIGURATION  (must be the FIRST Streamlit call)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
st.set_page_config(
    page_title=f"AI-RevOps-OS | {COMPANY_NAME}",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help": "https://github.com/yourusername/AI-RevOps-OS/issues",
        "Report a bug": "https://github.com/yourusername/AI-RevOps-OS/issues/new",
        "About": (
            f"# ⚡ AI-RevOps-OS\n"
            f"### {COMPANY_TAGLINE}\n\n"
            f"An AI-powered Revenue Operations Operating System built for "
            f"pre-settlement legal funding companies.\n\n"
            f"**Stack:** Python · Streamlit · SQLite · Plotly · Groq\n\n"
            f"**Cost:** \\$0.00\n\n"
            f"Built as a portfolio demonstration of end-to-end systems thinking, "
            f"workflow automation, and AI integration for revenue operations."
        ),
    },
)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 2: CUSTOM CSS INJECTION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CUSTOM_CSS = """
<style>
    /* ─── Sidebar branding header ─── */
    [data-testid="stSidebar"] > div:first-child { padding-top: 1rem; }

    /* ─── Metric cards: subtle border + shadow for depth ─── */
    [data-testid="stMetric"] {
        background-color: rgba(26, 31, 46, 0.6);
        border: 1px solid rgba(255, 255, 255, 0.08);
        border-radius: 8px;
        padding: 12px 16px;
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.15);
    }
    [data-testid="stMetricLabel"] {
        font-size: 0.85rem;
        color: rgba(250, 250, 250, 0.7);
    }
    [data-testid="stMetricValue"] { font-weight: 700; }

    /* ─── Tabs: command-center feel ─── */
    .stTabs [data-baseweb="tab-list"] { gap: 8px; }
    .stTabs [data-baseweb="tab"] {
        border-radius: 6px 6px 0 0;
        padding: 8px 20px;
    }

    /* ─── Misc polish ─── */
    .streamlit-expanderHeader { font-weight: 600; font-size: 0.95rem; }
    .stAlert { border-radius: 6px; }
    .stButton > button[kind="primary"] {
        border-radius: 6px;
        font-weight: 600;
        letter-spacing: 0.02em;
    }
    [data-testid="stDataFrame"] {
        border: 1px solid rgba(255, 255, 255, 0.06);
        border-radius: 6px;
    }
    footer { visibility: hidden; }

    [data-testid="stSidebarNav"] h2 {
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: rgba(250, 250, 250, 0.5);
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 3: SESSION STATE INITIALIZATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SESSION_DEFAULTS: dict[str, Any] = {
    # ─── Sales Playbook AI (Module 1) ───
    "selected_objection": "",
    "roleplay_history": [],
    "roleplay_active": False,
    "roleplay_scenario": None,
    # ─── Conference Pipeline (Module 2) ───
    "last_generated_sequence": None,
    "conference_filter": "Completed",
    # ─── Dashboard (Module 3) ───
    "dashboard_date_range": "Last 30 Days",
    "selected_rep": None,
    # ─── SOP Generator (Module 4) ───
    "last_generated_sop": None,
    "sop_save_pending": False,
    # ─── CEO Briefing (Module 5) ───
    "last_briefing": None,
    "last_report": None,
    # ─── Global ───
    "app_initialized": True,
    "db_generated": False,
    "ai_request_count": 0,
    "last_ai_request_time": None,
    # ─── Loop guards (internal) ───
    "_db_gen_attempts": 0,
    "last_db_regen_time": None,
}
for _k, _v in SESSION_DEFAULTS.items():
    st.session_state.setdefault(_k, _v)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 4: DATABASE GENERATION (in-process, no subprocess)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _import_generator() -> Callable[[], Any]:
    """Import the data generator's ``main()`` function lazily.

    Calling it directly (instead of spawning ``python data/...py`` via
    subprocess) is ~10× faster, propagates real tracebacks, avoids shell
    quoting issues, and respects whatever virtual-env Streamlit was
    launched in.
    """
    try:
        from data.generate_synthetic_data import main as _main  # type: ignore
        return _main
    except ImportError as exc:
        log.exception("Failed to import data.generate_synthetic_data")
        raise RuntimeError(
            f"Could not import the data generator "
            f"(`data/generate_synthetic_data.py` must expose a `main()` "
            f"function). Original error: {exc}"
        ) from exc


def generate_database(*, show_success: bool = True) -> bool:
    """Generate the synthetic SQLite database in-process.

    Returns True on success, False on failure (the caller decides whether
    to ``st.stop()``). All UI feedback is rendered inside this function.
    """
    generator_path = PROJECT_ROOT / GENERATOR_RELATIVE_PATH
    if not generator_path.exists():
        st.error(
            f"❌ Data generator not found at: `{generator_path}`\n\n"
            f"Please ensure `{GENERATOR_RELATIVE_PATH.as_posix()}` exists "
            f"in your project."
        )
        return False

    try:
        generator_main = _import_generator()
        with st.spinner("🔧 Generating synthetic database…"):
            generator_main()
    except SystemExit as exc:
        # Some scripts call sys.exit(); only treat non-zero codes as errors.
        if exc.code not in (None, 0):
            st.error(f"❌ Database generator exited with code `{exc.code}`.")
            return False
    except Exception as exc:  # noqa: BLE001
        log.exception("Database generation failed")
        st.error("❌ Unexpected error during database generation:")
        st.code("".join(traceback.format_exception_only(type(exc), exc)).strip())
        return False

    if not DB_PATH_OBJ.exists():
        st.error("❌ Generator completed but the database file was not created.")
        return False

    st.session_state["db_generated"] = True
    if show_success:
        st.success(
            f"✅ Database generated successfully! "
            f"({db_size_mb():.1f} MB with 500 attorneys, 1,200 cases, "
            f"and 90 days of activity data)"
        )
    return True


# ─── First-run auto-generation (loop-guarded) ───
# First check if DB exists AND is valid (not corrupted)
db_exists_and_valid = DB_PATH_OBJ.exists() and db_is_valid()

if not db_exists_and_valid:
    # If DB exists but is corrupted, delete it to trigger regeneration
    if DB_PATH_OBJ.exists() and not db_is_valid():
        try:
            log.warning("Database file exists but is corrupted or invalid. Removing it.")
            DB_PATH_OBJ.unlink()
        except OSError as e:
            st.error(
                f"❌ Failed to remove corrupted database: {esc(e)}\n\n"
                f"Please manually delete: `{DB_PATH}`"
            )
            st.stop()

    attempts = st.session_state["_db_gen_attempts"]
    if attempts >= MAX_DB_GEN_ATTEMPTS:
        st.error(
            f"❌ Database generation failed after {attempts} attempt(s). "
            f"Aborting auto-retry to prevent an infinite reload loop.\n\n"
            f"Run manually:  \n"
            f"```bash\npython {GENERATOR_RELATIVE_PATH.as_posix()}\n```"
        )
        st.stop()

    st.session_state["_db_gen_attempts"] = attempts + 1
    if generate_database(show_success=True):
        # Reset the guard on success so a future regenerate cycle starts fresh.
        st.session_state["_db_gen_attempts"] = 0
        st.rerun()
    else:
        st.stop()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 5: PAGE IMPORTS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
try:
    from modules.dashboard import render as render_dashboard
    from modules.sales_playbook import render as render_sales_playbook
    from modules.conference_pipeline import render as render_conference
    from modules.sop_generator import render as render_sop
    from modules.ceo_briefing import render as render_ceo
except ImportError as exc:
    log.exception("Module import failed")
    st.error(
        f"❌ Failed to import application modules:\n\n`{exc}`\n\n"
        f"Ensure all files exist in the `modules/` directory:\n"
        f"- `modules/dashboard.py`\n"
        f"- `modules/sales_playbook.py`\n"
        f"- `modules/conference_pipeline.py`\n"
        f"- `modules/sop_generator.py`\n"
        f"- `modules/ceo_briefing.py`"
    )
    st.stop()

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 6: PAGE REGISTRATION & NAVIGATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
pages = {
    "📊 Revenue Operations": [
        st.Page(
            render_dashboard,
            title="Pipeline & Accountability",
            icon="📊",
            default=True,
            url_path="dashboard",
        ),
        st.Page(
            render_conference,
            title="Conference Pipeline",
            icon="🤝",
            url_path="conferences",
        ),
    ],
    "🤖 AI Engines": [
        st.Page(
            render_sales_playbook,
            title="Sales Playbook AI",
            icon="🎯",
            url_path="sales-playbook",
        ),
        st.Page(
            render_sop,
            title="Workflow & SOP Generator",
            icon="📋",
            url_path="sop-generator",
        ),
    ],
    "👔 Executive": [
        st.Page(
            render_ceo,
            title="CEO Decision Briefing",
            icon="👔",
            url_path="ceo-briefing",
        ),
    ],
}
current_page = st.navigation(pages)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 7: SIDEBAR — THE GLOBAL "FRAME"
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
def _render_sidebar() -> None:
    with st.sidebar:
        # ─── Branding header (every {var} is HTML-escaped) ───
        st.markdown(
            f"""
            <div style="text-align: center; padding: 0.5rem 0 1rem 0;">
                <span style="font-size: 2.5rem;">⚡</span>
                <h1 style="margin: 0; font-size: 1.4rem; font-weight: 700; color: #FAFAFA;">
                    AI-RevOps-OS
                </h1>
                <p style="margin: 0.2rem 0 0 0; font-size: 0.78rem; color: rgba(250,250,250,0.6);">
                    {esc(COMPANY_NAME)}
                </p>
                <p style="margin: 0; font-size: 0.68rem; color: rgba(250,250,250,0.4); font-style: italic;">
                    {esc(COMPANY_TAGLINE)}
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        # ─── System Status ───
        st.markdown(
            "<p style='font-size:0.72rem; text-transform:uppercase; "
            "letter-spacing:0.08em; color:rgba(250,250,250,0.45); "
            "margin-bottom:0.5rem; font-weight:600;'>System Status</p>",
            unsafe_allow_html=True,
        )

        # AI Engine — single icon, no duplicate emoji prefix
        if GROQ_API_KEY:
            st.success("AI Engine: Connected", icon="🤖")
        else:
            st.warning("AI Engine: Demo Mode", icon="🔌")
            with st.expander("⚙️ Enable Live AI", expanded=False):
                st.markdown(
                    """
                    The app works in **Demo Mode** without an API key —
                    all AI features show structured placeholders.

                    To enable **live AI responses**:

                    1. Sign up free at [console.groq.com](https://console.groq.com)
                    2. Generate an API key
                    3. Set the environment variable:

                    **Local:**
                    ```bash
                    export GROQ_API_KEY='gsk_...'
                    ```

                    **Streamlit Cloud:** add to `.streamlit/secrets.toml`:
                    ```toml
                    GROQ_API_KEY = "gsk_..."
                    ```
                    """
                )

        # Database status — single icon
        if DB_PATH_OBJ.exists():
            st.success(f"Database: Active ({db_size_mb():.1f} MB)", icon="🗄️")
        else:
            st.error("Database: Not Found", icon="🗄️")

        st.divider()

        # ─── KPI Targets ───
        with st.expander("🎯 KPI Targets", expanded=False):
            st.markdown(
                f"""
                | Metric | Target |
                |--------|--------|
                | Daily Calls/Rep | {KPI_TARGETS['daily_calls_per_rep']} |
                | Daily Emails/Rep | {KPI_TARGETS['daily_emails_per_rep']} |
                | Weekly Meetings/Rep | {KPI_TARGETS['weekly_meetings_per_rep']} |
                | Pipeline Conversion | {KPI_TARGETS['pipeline_conversion_rate']*100:.0f}% |
                | Conference Follow-Up | {KPI_TARGETS['post_conference_followup_rate']*100:.0f}% |
                | CEO Time Reduction | {KPI_TARGETS['ceo_time_reduction_target']*100:.0f}% |
                | Avg Days to Fund | {KPI_TARGETS['avg_days_to_fund']} |
                | Dashboard Deploy | {KPI_TARGETS['dashboard_deploy_days']} days |
                | Playbook Deploy | {KPI_TARGETS['playbook_deploy_days']} days |
                """
            )

        # ─── Sales Team (escaped) ───
        with st.expander("👥 Sales Team", expanded=False):
            for rep in SALES_REPS_DICTS:
                st.markdown(
                    f"**{esc(rep.get('name', '—'))}** — {esc(rep.get('role', '—'))}  \n"
                    f"<span style='color:rgba(250,250,250,0.5); font-size:0.75rem;'>"
                    f"Region: {esc(rep.get('region', '—'))}</span>",
                    unsafe_allow_html=True,
                )

        st.divider()

        # ─── Session Info ───
        st.markdown(
            f"<p style='font-size:0.68rem; color:rgba(250,250,250,0.35);'>"
            f"Session: {esc(datetime.now().strftime('%Y-%m-%d %H:%M'))}<br>"
            f"AI Requests: {int(st.session_state.get('ai_request_count', 0))}<br>"
            f"Industry: {esc(COMPANY_INDUSTRY)}"
            f"</p>",
            unsafe_allow_html=True,
        )

        # ─── Data Refresh (no subprocess; calls main() directly) ───
        if st.button("🔄 Regenerate Data", use_container_width=True, type="secondary"):
            # Rate limiting: prevent rapid regeneration to avoid DoS
            last_regen = st.session_state.get("last_db_regen_time")
            if last_regen and (time.time() - last_regen) < DB_REGEN_RATE_LIMIT_SECONDS:
                remaining = int(DB_REGEN_RATE_LIMIT_SECONDS - (time.time() - last_regen))
                st.warning(f"Please wait {remaining} seconds before regenerating again.")
                return

            try:
                if DB_PATH_OBJ.exists():
                    DB_PATH_OBJ.unlink()
            except OSError as exc:
                st.error(f"Could not delete existing DB: {esc(exc)}")
            else:
                # Reset the loop guard for a fresh attempt budget.
                st.session_state["_db_gen_attempts"] = 0
                if generate_database(show_success=False):
                    st.session_state["last_db_regen_time"] = time.time()
                    st.success("✅ Data regenerated!")
                    st.rerun()

        st.divider()

        # ─── Footer ───
        st.markdown(
            """
            <div style="text-align: center; padding-top: 0.5rem;">
                <p style="font-size: 0.65rem; color: rgba(250,250,250,0.3); line-height: 1.6;">
                    Built with Python · Streamlit · SQLite · Plotly · Groq<br>
                    Zero-cost AI Revenue Operations prototype<br>
                    <br>
                    <a href="https://github.com/yourusername/AI-RevOps-OS"
                       style="color: rgba(250,250,250,0.4); text-decoration: none;"
                       target="_blank" rel="noopener noreferrer">
                       📂 GitHub Repository
                    </a>
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )


_render_sidebar()


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# STEP 8: EXECUTE CURRENT PAGE  (with error boundary)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
try:
    current_page.run()
except Exception as exc:  # noqa: BLE001 — top-level boundary on purpose
    log.exception("Page render crashed: %s", current_page)
    st.error("💥 This page crashed while rendering.")
    page_label = getattr(current_page, "title", None) or getattr(current_page, "url_path", "unknown")
    st.markdown(
        f"**Page:** `{esc(page_label)}`  \n"
        f"**Error:** `{esc(type(exc).__name__)}: {esc(exc)}`"
    )
    with st.expander("🔍 Show full traceback (for debugging)", expanded=False):
        st.code("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    st.info(
        "Other pages should still work — pick one from the sidebar, "
        "or click **🔄 Regenerate Data** if you suspect data corruption."
    )