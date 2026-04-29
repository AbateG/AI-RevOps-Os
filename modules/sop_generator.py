"""
Module 4 — Workflow Mapping & SOP Generator
===========================================
Standardizes execution across sales, marketing, and operations.

KPI: Full revenue workflows documented with high SOP completeness.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date
from typing import Any, Final

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import PIPELINE_STAGES
from utils.ai_engine import generate_response, generate_sop
from utils.charts import apply_dark_theme, kpi_gauge
from utils.db import execute, query_df

log = logging.getLogger(__name__)

_CACHE_TTL: Final[int] = 60
_TARGET_SOP_COUNT: Final[int] = 20  # Aspirational — 20 SOPs ≈ "fully documented"


# ─────────────────────────────────────────────────────────────
# WORKFLOW TEMPLATES (immutable)
# ─────────────────────────────────────────────────────────────
WORKFLOW_TEMPLATES: Final[dict[str, dict[str, Any]]] = {
    "Lead-to-Funding Pipeline": {
        "department": "Sales & Operations",
        "steps": (
            {"step": "Attorney Identified",            "owner": "Sales Rep",                    "tools": "CRM, LinkedIn"},
            {"step": "Initial Outreach",               "owner": "Sales Rep",                    "tools": "Email, Phone, LinkedIn"},
            {"step": "Meeting / Discovery",            "owner": "Sales Rep",                    "tools": "Zoom, CRM"},
            {"step": "Relationship Established",       "owner": "Sales Rep",                    "tools": "CRM"},
            {"step": "Case Submitted by Attorney",     "owner": "Attorney → Intake Team",       "tools": "Portal, Email"},
            {"step": "Case Review & Underwriting",     "owner": "Underwriting Team",            "tools": "Internal System"},
            {"step": "Funding Decision",               "owner": "Underwriting Manager",         "tools": "Internal System"},
            {"step": "Funding Disbursement",           "owner": "Finance Team",                 "tools": "Banking, CRM"},
            {"step": "Case Monitoring",                "owner": "Operations Team",              "tools": "CRM, Phone"},
            {"step": "Repayment Processing",           "owner": "Finance Team",                 "tools": "Banking"},
        ),
        "bottlenecks": ("Case Review & Underwriting", "Funding Decision"),
        "description": "End-to-end workflow from identifying an attorney prospect to receiving repayment.",
    },
    "Conference Follow-Up Workflow": {
        "department": "Marketing & Sales",
        "steps": (
            {"step": "Pre-Event: Target List Prep",     "owner": "Marketing",      "tools": "CRM, Event App"},
            {"step": "During Event: Lead Capture",     "owner": "Sales Rep",      "tools": "Mobile App, Cards"},
            {"step": "During Event: Conversation Log", "owner": "Sales Rep",      "tools": "Notes App"},
            {"step": "Post-Event: Data Entry (24hrs)", "owner": "Sales Rep",      "tools": "CRM"},
            {"step": "Post-Event: Lead Tiering",       "owner": "Sales Manager",  "tools": "CRM"},
            {"step": "Day 1-3: Personalized Follow-Up","owner": "Sales Rep",      "tools": "Email, LinkedIn"},
            {"step": "Day 7: Second Touch",            "owner": "Sales Rep",      "tools": "Phone, Email"},
            {"step": "Day 14: Meeting Request",        "owner": "Sales Rep",      "tools": "Email, Calendar"},
            {"step": "Day 30: Long-Term Nurture",      "owner": "Marketing",      "tools": "Email Automation"},
        ),
        "bottlenecks": ("Post-Event: Data Entry (24hrs)", "Day 1-3: Personalized Follow-Up"),
        "description": "Full pre-to-post conference workflow ensuring zero lead leakage.",
    },
    "New Rep Onboarding": {
        "department": "Sales",
        "steps": (
            {"step": "Pre-Start: System Access Setup",     "owner": "IT / Sales Ops",   "tools": "CRM, Email, Slack"},
            {"step": "Day 1: Company & Industry Overview","owner": "Sales Manager",     "tools": "Training Deck"},
            {"step": "Days 2-3: Product Deep-Dive",       "owner": "Sales Manager",     "tools": "Knowledge Base"},
            {"step": "Days 4-5: CRM & Tools Training",    "owner": "Sales Ops",         "tools": "CRM"},
            {"step": "Week 2: Shadowing Calls",           "owner": "Senior Rep",        "tools": "Phone, Zoom"},
            {"step": "Week 3: Supervised Calls",          "owner": "Sales Manager",     "tools": "Phone, CRM"},
            {"step": "Week 4: Independent Outreach",      "owner": "New Rep",           "tools": "Phone, Email, LinkedIn"},
            {"step": "Day 30: First Assessment",          "owner": "Sales Manager",     "tools": "KPI Dashboard"},
            {"step": "Day 60: Pipeline Review",           "owner": "Sales Manager",     "tools": "CRM, Dashboard"},
            {"step": "Day 90: Full Ramp Assessment",      "owner": "VP Sales / CEO",    "tools": "Dashboard"},
        ),
        "bottlenecks": ("Week 2: Shadowing Calls", "Day 30: First Assessment"),
        "description": "30-60-90 day onboarding ensuring new reps ramp to full productivity.",
    },
    "Intake-to-Funding Operations": {
        "department": "Operations",
        "steps": (
            {"step": "Case Submission Received",    "owner": "Intake Coordinator",   "tools": "Portal, Email"},
            {"step": "Document Completeness Check", "owner": "Intake Coordinator",   "tools": "Checklist"},
            {"step": "Attorney Verification",       "owner": "Compliance",           "tools": "Bar Directory"},
            {"step": "Case Merit Evaluation",       "owner": "Underwriter",          "tools": "Case Database"},
            {"step": "Settlement Estimate",         "owner": "Senior Underwriter",   "tools": "Analysis Tools"},
            {"step": "Funding Amount Calculation",  "owner": "Senior Underwriter",   "tools": "Pricing Model"},
            {"step": "Approval / Denial Decision",  "owner": "Underwriting Manager", "tools": "Internal System"},
            {"step": "Contract Generation",         "owner": "Legal / Ops",          "tools": "Document Gen"},
            {"step": "Plaintiff Signature",         "owner": "Plaintiff → Ops",      "tools": "DocuSign"},
            {"step": "Funding Disbursement",        "owner": "Finance",              "tools": "Banking"},
        ),
        "bottlenecks": ("Case Merit Evaluation", "Plaintiff Signature"),
        "description": "Internal operations workflow from case submission to funds disbursed.",
    },
}


def _scalar(df: pd.DataFrame, col: str, default: Any = 0) -> Any:
    if df is None or df.empty or col not in df.columns:
        return default
    v = df[col].iloc[0]
    return default if pd.isna(v) else v


def _stable_key(prefix: str, *parts: str) -> str:
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


# ─────────────────────────────────────────────────────────────
# CACHED, PARAMETERIZED QUERIES
# ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_sops_index() -> pd.DataFrame:
    return query_df(
        "SELECT sop_id, title, department, workflow_area, version, status, "
        "       created_date, last_updated, owner "
        "FROM sops ORDER BY department, title LIMIT 200"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_sop_content(sop_id: int) -> str:
    df = query_df("SELECT content FROM sops WHERE sop_id = ?", (int(sop_id),))
    return str(_scalar(df, "content", "") or "")


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_pipeline_bottlenecks() -> pd.DataFrame:
    placeholders = ",".join("?" * 2)
    return query_df(
        f"SELECT pipeline_stage, "
        f"       AVG(days_in_current_stage) AS avg_days, "
        f"       COUNT(*)                    AS case_count, "
        f"       SUM(CASE WHEN is_stalled = 1 THEN 1 ELSE 0 END) AS stalled_count "
        f"FROM cases WHERE pipeline_stage NOT IN ({placeholders}) "
        f"GROUP BY pipeline_stage",
        ("Funded", "Repayment Received"),
    )


def _save_sop(title: str, dept: str, content: str) -> bool:
    """
    Persist an AI-generated SOP with UPSERT logic (INSERT or UPDATE).

    If an SOP with the same title and department already exists, updates it instead
    of creating a duplicate, incrementing the version number.
    Returns True on success, False on failure.
    """
    today_iso = date.today().isoformat()
    try:
        # First check if SOP already exists
        from utils.db import fetch_one
        existing = fetch_one(
            "SELECT sop_id, version FROM sops WHERE title = ? AND department = ?",
            (title, dept),
        )

        if existing:
            # Update existing SOP and increment version
            current_version = float(existing["version"])
            new_version = f"{current_version + 0.1:.1f}"
            execute(
                "UPDATE sops SET content = ?, last_updated = ?, version = ?, status = 'Updated' "
                "WHERE sop_id = ?",
                (content, today_iso, new_version, existing["sop_id"]),
            )
            log.info("Updated existing SOP: %r (v%s → v%s)", title, existing["version"], new_version)
        else:
            # Create new SOP
            execute(
                "INSERT INTO sops (title, department, workflow_area, version, status, "
                "                  content, created_date, last_updated, owner) "
                "VALUES (?, ?, ?, '1.0', 'Draft', ?, ?, ?, 'AI Generated')",
                (title, dept, title, content, today_iso, today_iso),
            )
            log.info("Created new SOP: %r", title)

        return True
    except Exception:
        log.exception("Failed to save SOP %r", title)
        return False


# ─────────────────────────────────────────────────────────────
# TABS
# ─────────────────────────────────────────────────────────────
def _tab_workflow_maps() -> None:
    st.subheader("Interactive Workflow Maps")
    choice = st.selectbox("Select Workflow", list(WORKFLOW_TEMPLATES), key="wf_choice")
    workflow = WORKFLOW_TEMPLATES[choice]

    st.markdown(f"**Department:** {workflow['department']}")
    st.markdown(f"**Description:** {workflow['description']}")
    st.markdown("---")

    bottlenecks = set(workflow.get("bottlenecks", ()))
    steps = workflow["steps"]

    st.markdown("##### Process Flow")
    for i, step in enumerate(steps):
        is_bn = step["step"] in bottlenecks
        icon = "🔴" if is_bn else "🟢"
        tag = " ⚠️ **BOTTLENECK**" if is_bn else ""
        c1, c2, c3, c4 = st.columns([0.5, 3, 2, 2])
        c1.markdown(f"### {icon}")
        c2.markdown(f"**Step {i + 1}:** {step['step']}{tag}")
        c3.markdown(f"👤 {step['owner']}")
        c4.markdown(f"🔧 {step['tools']}")
        if i < len(steps) - 1:
            st.markdown(
                "<div style='text-align:center; color:#555; font-size:20px;'>↓</div>",
                unsafe_allow_html=True,
            )

    st.markdown("---")
    st.markdown("##### Workflow Health")
    total_steps = len(steps)
    bn_count = len(bottlenecks)
    unique_owners = len({s["owner"] for s in steps})
    complexity = min(100, total_steps * 2 + bn_count * 5 + unique_owners * 3)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Steps", total_steps)
    m2.metric("Bottlenecks", bn_count)
    m3.metric("Handoffs (unique owners)", unique_owners)
    m4.metric("Complexity Score", f"{complexity}/100")


def _tab_generate() -> None:
    st.subheader("🤖 AI SOP Generator")
    st.markdown("Describe a workflow and the AI will generate a complete, standardized SOP.")

    col_in, col_out = st.columns([1, 2])

    with col_in:
        sop_name = st.text_input(
            "SOP Title", max_chars=200,
            placeholder="e.g., Post-Conference Lead Follow-Up", key="sop_title",
        ).strip()
        sop_dept = st.selectbox(
            "Department",
            ("Sales", "Marketing", "Operations", "Finance", "HR"),
            key="sop_dept",
        )
        use_template = st.checkbox("Start from a workflow template", key="sop_use_tpl")

        if use_template:
            tpl_choice = st.selectbox(
                "Template", list(WORKFLOW_TEMPLATES), key="sop_template"
            )
            wf = WORKFLOW_TEMPLATES[tpl_choice]
            steps_text = "\n".join(f"- {s['step']} (Owner: {s['owner']})" for s in wf["steps"])
            default_desc = f"{wf['description']}\n\nSteps:\n{steps_text}"
        else:
            default_desc = ""

        sop_desc = st.text_area(
            "Workflow Description",
            value=default_desc,
            height=240,
            max_chars=8_000,
            placeholder=(
                "Describe the workflow in plain language. Include:\n"
                "- What triggers this workflow?\n"
                "- What are the main steps?\n"
                "- Who is involved?\n"
                "- What's the desired outcome?\n"
                "- Any known issues or bottlenecks?"
            ),
            key="sop_desc",
        ).strip()

        generate_clicked = st.button(
            "📋 Generate SOP", type="primary",
            use_container_width=True, key="btn_sop_gen",
        )

    with col_out:
        # 1) Generation step → store result in session state (NOT nested!)
        if generate_clicked:
            if not sop_name or not sop_desc:
                st.warning("Please fill in the SOP title and description.")
            else:
                try:
                    with st.spinner("Generating comprehensive SOP..."):
                        content = generate_sop(sop_name, sop_desc)
                    st.session_state["pending_sop"] = {
                        "title": sop_name, "dept": sop_dept, "content": content,
                    }
                except Exception:
                    log.exception("SOP generation failed")
                    st.error("Failed to generate SOP. Check logs / API key.")

        # 2) Render any pending SOP independently of the generate click.
        pending = st.session_state.get("pending_sop")
        if pending:
            st.markdown(f"### 📋 {pending['title']}")
            st.markdown(f"*Department: {pending['dept']}*")
            st.markdown("---")
            st.markdown(pending["content"])

            save_col, discard_col = st.columns(2)
            if save_col.button("💾 Save to SOP Library",
                               use_container_width=True, key="btn_sop_save"):
                if _save_sop(pending["title"], pending["dept"], pending["content"]):
                    st.success("✅ SOP saved to library!")
                    _q_sops_index.clear()  # invalidate cache
                    st.session_state.pop("pending_sop", None)
                else:
                    st.error("Failed to save SOP.")
            if discard_col.button("🗑️ Discard",
                                  use_container_width=True, key="btn_sop_discard"):
                st.session_state.pop("pending_sop", None)
                st.rerun()


def _tab_library() -> None:
    st.subheader("📚 SOP Library")
    df = _q_sops_index()
    if df.empty:
        st.info("No SOPs found. Generate your first SOP using the AI Generator tab.")
        return

    status_counts = df["status"].value_counts()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total SOPs", len(df))
    c2.metric("Active",     int(status_counts.get("Active", 0)))
    c3.metric("In Review",  int(status_counts.get("Review", 0)))
    c4.metric("Drafts",     int(status_counts.get("Draft",  0)))

    st.plotly_chart(
        kpi_gauge(len(df), _TARGET_SOP_COUNT, "SOP Completeness"),
        use_container_width=True,
    )

    st.markdown("---")
    departments = sorted(df["department"].dropna().unique().tolist())
    dept_filter = st.multiselect(
        "Filter by Department", departments, default=departments, key="lib_filter",
    )

    status_emoji = {"Active": "🟢", "Review": "🟡", "Draft": "⚪", "Approved": "✅"}
    for sop in df[df["department"].isin(dept_filter)].itertuples(index=False):
        emoji = status_emoji.get(sop.status, "⚪")
        with st.expander(f"{emoji} [{sop.department}] {sop.title} (v{sop.version})"):
            st.markdown(f"**Status:** {sop.status} | **Owner:** {sop.owner}")
            st.markdown(f"**Created:** {sop.created_date} | **Updated:** {sop.last_updated}")
            content = _q_sop_content(sop.sop_id)
            if content:
                st.markdown("---")
                st.markdown(content)


def _tab_bottleneck() -> None:
    st.subheader("🔍 Bottleneck Detection & Analysis")
    st.markdown("AI-powered identification of workflow bottlenecks and recommended fixes.")

    df = _q_pipeline_bottlenecks()
    if df.empty:
        st.info("No active pipeline data to analyze.")
        return

    stage_order = {s: i for i, s in enumerate(PIPELINE_STAGES)}
    df = df.assign(order=df["pipeline_stage"].map(stage_order)).sort_values("order")

    fig = px.bar(
        df, x="pipeline_stage", y="avg_days",
        color="stalled_count", color_continuous_scale="OrRd",
        title="Average Days in Stage (color = stalled deal count)",
        labels={"avg_days": "Avg Days",
                "pipeline_stage": "Stage",
                "stalled_count": "Stalled"},
    )
    apply_dark_theme(fig).update_layout(height=400)
    st.plotly_chart(fig, use_container_width=True)

    if st.button("🤖 Run AI Bottleneck Analysis", type="primary", key="btn_bn_run"):
        try:
            with st.spinner("Analyzing bottlenecks..."):
                analysis = generate_response(
                    "You are an operations consultant specializing in pre-settlement "
                    "legal funding workflows.",
                    (f"Analyze these pipeline bottlenecks for a pre-settlement "
                     f"funding company:\n\n{df.to_string(index=False)}\n\n"
                     "Provide:\n"
                     "1. **Top 3 Bottlenecks** — which stages cause the most friction\n"
                     "2. **Root Cause Analysis** — likely reasons for each bottleneck\n"
                     "3. **Impact Assessment** — estimated revenue impact of delays\n"
                     "4. **Recommended Fixes** — specific, actionable changes\n"
                     "5. **Quick Wins** — what can be fixed in the next 7 days\n"
                     "6. **AI Automation Opportunities** — which bottlenecks AI can reduce"),
                )
        except Exception:
            log.exception("Bottleneck analysis failed")
            st.error("Failed to generate analysis. Check logs / API key.")
            return
        st.markdown(analysis)


def render() -> None:
    """Streamlit entry point — Module 4."""
    st.title("📋 Workflow & SOP Generator")
    st.caption("Map, standardize, and automate every revenue workflow — powered by AI.")

    t1, t2, t3, t4 = st.tabs([
        "🗺️ Workflow Maps",
        "🤖 AI SOP Generator",
        "📚 SOP Library",
        "🔍 Bottleneck Analysis",
    ])
    with t1: _tab_workflow_maps()
    with t2: _tab_generate()
    with t3: _tab_library()
    with t4: _tab_bottleneck()


__all__ = ["render"]