"""
Module 5 — CEO Decision Briefing & Support
==========================================
Reduces executive workload by ≥50% via AI-generated insights and automation.

KPI: 50%+ reduction in CEO sales-management time within 90 days.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import KPI_TARGETS, SALES_REPS_DICTS as SALES_REPS
from utils.ai_engine import generate_ceo_briefing, generate_response
from utils.charts import apply_dark_theme, kpi_gauge
from utils.db import query_df

log = logging.getLogger(__name__)

# Cache TTL — long enough to feel snappy, short enough to feel "live".
_CACHE_TTL: Final[int] = 60  # seconds

PIPELINE_OPEN_STAGES: Final[tuple[str, ...]] = (
    "Prospect Identified", "Attorney Contacted", "Meeting Scheduled",
    "Relationship Established", "Case Submitted", "Under Review", "Funding Approved",
)

_CAPACITY_THRESHOLD_USD: Final[float] = 500_000.0


# ─────────────────────────────────────────────────────────────
# SAFE-ACCESS HELPERS
# ─────────────────────────────────────────────────────────────
def _scalar(df: pd.DataFrame, col: str, default: Any = 0) -> Any:
    """Return df[col].iloc[0] or `default` if df is empty / value is NaN."""
    if df is None or df.empty or col not in df.columns:
        return default
    val = df[col].iloc[0]
    if pd.isna(val):
        return default
    return val


# ─────────────────────────────────────────────────────────────
# CACHED QUERIES (parameterized — SQL-injection safe)
# ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_revenue_funded_since(cutoff_iso: str) -> float:
    df = query_df(
        "SELECT COALESCE(SUM(funding_amount_approved), 0) AS total "
        "FROM cases WHERE date_funded >= ?",
        (cutoff_iso,),
    )
    return float(_scalar(df, "total", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_revenue_funded_between(start_iso: str, end_iso: str) -> float:
    df = query_df(
        "SELECT COALESCE(SUM(funding_amount_approved), 0) AS total "
        "FROM cases WHERE date_funded >= ? AND date_funded < ?",
        (start_iso, end_iso),
    )
    return float(_scalar(df, "total", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_count_cases_submitted_since(cutoff_iso: str) -> int:
    df = query_df(
        "SELECT COUNT(*) AS cnt FROM cases WHERE date_submitted >= ?",
        (cutoff_iso,),
    )
    return int(_scalar(df, "cnt", 0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_stalled_summary() -> tuple[int, float]:
    df = query_df(
        "SELECT COUNT(*) AS cnt, "
        "       COALESCE(SUM(funding_amount_requested), 0) AS total "
        "FROM cases WHERE is_stalled = 1"
    )
    return int(_scalar(df, "cnt", 0)), float(_scalar(df, "total", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_team_avg_kpi(cutoff_iso: str) -> float:
    df = query_df(
        "SELECT ROUND(AVG(kpi_score), 1) AS avg_kpi "
        "FROM rep_performance WHERE performance_date >= ?",
        (cutoff_iso,),
    )
    return float(_scalar(df, "avg_kpi", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_rep_extreme(cutoff_iso: str, *, top: bool) -> tuple[str, float]:
    direction = "DESC" if top else "ASC"
    df = query_df(
        f"SELECT rep_name, ROUND(AVG(kpi_score), 1) AS avg_kpi "
        f"FROM rep_performance WHERE performance_date >= ? "
        f"GROUP BY rep_name ORDER BY avg_kpi {direction} LIMIT 1",
        (cutoff_iso,),
    )
    return str(_scalar(df, "rep_name", "N/A")), float(_scalar(df, "avg_kpi", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_ceo_task_counts() -> tuple[int, int]:
    pending = int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM ceo_tasks "
        "WHERE status IN ('Pending', 'In Progress')"
    ), "cnt", 0))
    automatable = int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM ceo_tasks "
        "WHERE ai_automatable = 1 AND status IN ('Pending', 'In Progress')"
    ), "cnt", 0))
    return pending, automatable


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_conf_leads_pending() -> int:
    return int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM conference_leads WHERE follow_up_status = 'Pending'"
    ), "cnt", 0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_rep_snapshot(cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, "
        "       ROUND(AVG(kpi_score), 1)         AS avg_kpi, "
        "       SUM(deals_closed)                AS deals, "
        "       ROUND(SUM(revenue_closed), 0)    AS revenue, "
        "       ROUND(AVG(calls_made), 0)        AS avg_calls "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name ORDER BY avg_kpi DESC LIMIT 50",
        (cutoff_iso,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_ceo_tasks_full() -> pd.DataFrame:
    return query_df(
        "SELECT task_type, status, priority, ai_automatable, "
        "       estimated_hours, actual_hours, description FROM ceo_tasks LIMIT 100"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_open_pipeline_total() -> tuple[int, float]:
    placeholders = ",".join("?" * len(PIPELINE_OPEN_STAGES))
    df = query_df(
        f"SELECT COUNT(*) AS cases, "
        f"       COALESCE(SUM(funding_amount_requested), 0) AS value "
        f"FROM cases WHERE pipeline_stage IN ({placeholders})",
        PIPELINE_OPEN_STAGES,
    )
    return int(_scalar(df, "cases", 0)), float(_scalar(df, "value", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_rep_perf_window(cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, ROUND(AVG(kpi_score),1) AS avg_kpi, "
        "       SUM(deals_closed) AS deals, "
        "       ROUND(SUM(revenue_closed),0) AS rev "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name LIMIT 50",
        (cutoff_iso,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_top_conferences() -> pd.DataFrame:
    return query_df(
        "SELECT conference_name, roi, total_leads_captured, revenue_attributed "
        "FROM conferences WHERE status = 'Completed' "
        "ORDER BY roi DESC LIMIT 5"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_state_distribution() -> pd.DataFrame:
    return query_df(
        "SELECT state, COUNT(*) AS attorney_count "
        "FROM attorneys GROUP BY state ORDER BY attorney_count DESC LIMIT 10"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_coaching(cutoff_30_iso: str, cutoff_7_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, "
        "       ROUND(AVG(kpi_score), 1) AS avg_kpi_30d, "
        "       ROUND(AVG(CASE WHEN performance_date >= ? "
        "                       THEN kpi_score END), 1) AS avg_kpi_7d, "
        "       SUM(CASE WHEN kpi_score < 50 THEN 1 ELSE 0 END) AS low_kpi_days, "
        "       COUNT(*) AS total_days "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name ORDER BY avg_kpi_30d ASC",
        (cutoff_7_iso, cutoff_30_iso),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_weekly_revenue(cutoff_iso: str) -> tuple[float, int]:
    df = query_df(
        "SELECT COALESCE(SUM(funding_amount_approved), 0) AS funded, "
        "       COUNT(CASE WHEN pipeline_stage = 'Funded' THEN 1 END) AS deals_funded "
        "FROM cases WHERE date_funded >= ?",
        (cutoff_iso,),
    )
    return float(_scalar(df, "funded", 0.0)), int(_scalar(df, "deals_funded", 0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_weekly_rep_summary(cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, "
        "       ROUND(AVG(kpi_score), 1)       AS kpi, "
        "       SUM(calls_made)                AS calls, "
        "       SUM(emails_sent)               AS emails, "
        "       SUM(meetings_held)             AS meetings, "
        "       SUM(deals_closed)              AS deals, "
        "       ROUND(SUM(revenue_closed), 0)  AS revenue "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name ORDER BY kpi DESC",
        (cutoff_iso,),
    )


# ─────────────────────────────────────────────────────────────
# SHARED METRICS (computed once, reused across tabs)
# ─────────────────────────────────────────────────────────────
@dataclass(frozen=True, slots=True)
class WeekMetrics:
    revenue_week: float
    revenue_prev: float
    new_cases: int
    stalled_count: int
    stalled_value: float
    team_avg_kpi: float
    top_rep: str
    top_rep_kpi: float
    bottom_rep: str
    bottom_rep_kpi: float
    pending_tasks: int
    automatable_tasks: int
    conf_pending: int

    @property
    def revenue_delta(self) -> float:
        return self.revenue_week - self.revenue_prev


def _compute_week_metrics(today: date) -> WeekMetrics:
    seven_days_ago     = (today - timedelta(days=7)).isoformat()
    fourteen_days_ago  = (today - timedelta(days=14)).isoformat()
    stalled_count, stalled_value = _q_stalled_summary()
    pending, automatable = _q_ceo_task_counts()
    top_name, top_kpi    = _q_rep_extreme(seven_days_ago, top=True)
    bot_name, bot_kpi    = _q_rep_extreme(seven_days_ago, top=False)

    return WeekMetrics(
        revenue_week     = _q_revenue_funded_since(seven_days_ago),
        revenue_prev     = _q_revenue_funded_between(fourteen_days_ago, seven_days_ago),
        new_cases        = _q_count_cases_submitted_since(seven_days_ago),
        stalled_count    = stalled_count,
        stalled_value    = stalled_value,
        team_avg_kpi     = _q_team_avg_kpi(seven_days_ago),
        top_rep          = top_name,
        top_rep_kpi      = top_kpi,
        bottom_rep       = bot_name,
        bottom_rep_kpi   = bot_kpi,
        pending_tasks    = pending,
        automatable_tasks= automatable,
        conf_pending     = _q_conf_leads_pending(),
    )


# ─────────────────────────────────────────────────────────────
# TAB RENDERERS
# ─────────────────────────────────────────────────────────────
def _tab_briefing(today: date, m: WeekMetrics) -> None:
    st.subheader("📊 This Week's Executive Briefing")

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("💰 Revenue (7d)", f"${m.revenue_week:,.0f}",
              delta=f"${m.revenue_delta:+,.0f} vs prev week")
    k2.metric("📂 New Cases (7d)", m.new_cases)
    k3.metric("🚨 Stalled Deals", m.stalled_count,
              delta=f"${m.stalled_value:,.0f} at risk", delta_color="inverse")
    k4.metric("📈 Team KPI Avg", f"{m.team_avg_kpi}/100")
    k5.metric("📋 Your Pending Tasks", m.pending_tasks,
              delta=f"{m.automatable_tasks} AI-automatable", delta_color="inverse")

    st.divider()

    if st.button("🤖 Generate AI Briefing", type="primary",
                 use_container_width=True, key="btn_gen_briefing"):
        data_summary = (
            f"WEEKLY DATA SUMMARY (Last 7 Days):\n"
            f"- Revenue Funded: ${m.revenue_week:,.0f} (prev week: ${m.revenue_prev:,.0f})\n"
            f"- New Cases Submitted: {m.new_cases}\n"
            f"- Stalled Deals: {m.stalled_count} worth ${m.stalled_value:,.0f}\n"
            f"- Team Avg KPI: {m.team_avg_kpi}/100\n"
            f"- Top Performer: {m.top_rep} ({m.top_rep_kpi}/100)\n"
            f"- Needs Coaching: {m.bottom_rep} ({m.bottom_rep_kpi}/100)\n"
            f"- CEO Pending Tasks: {m.pending_tasks} ({m.automatable_tasks} AI-automatable)\n"
            f"- Conference Leads Awaiting Follow-Up: {m.conf_pending}\n"
            f"- Target Conversion Rate: {KPI_TARGETS['pipeline_conversion_rate']*100:.0f}%\n"
            f"- Target Daily Calls/Rep: {KPI_TARGETS['daily_calls_per_rep']}\n"
            f"- Target Post-Conference Follow-Up: {KPI_TARGETS['post_conference_followup_rate']*100:.0f}%\n"
        )
        try:
            with st.spinner("Generating executive briefing..."):
                briefing = generate_ceo_briefing(data_summary)
        except Exception:
            log.exception("AI briefing generation failed")
            st.error("Failed to generate briefing. Check logs / API key.")
            return

        st.markdown("---")
        st.markdown("### 📋 AI Executive Briefing")
        st.markdown(briefing)

    st.markdown("---")
    st.subheader("👥 Rep Performance Snapshot")

    df_snap = _q_rep_snapshot((today - timedelta(days=7)).isoformat())
    if df_snap.empty:
        st.info("No rep performance data in the last 7 days.")
        return

    medals = ("🥇", "🥈", "🥉")
    for i, row in enumerate(df_snap.itertuples(index=False)):
        kpi_val = row.avg_kpi or 0
        emoji = medals[i] if i < 3 else ("🔴" if kpi_val < 50 else "⚪")
        st.markdown(
            f"{emoji} **{row.rep_name}** — KPI: {kpi_val}/100 | "
            f"Deals: {row.deals or 0} | Revenue: ${(row.revenue or 0):,.0f} | "
            f"Avg Calls/Day: {row.avg_calls or 0}"
        )


def _tab_workload() -> None:
    st.subheader("⏱️ CEO Workload Analysis")
    st.markdown("Identify how the CEO spends time — and where AI can take over.")

    df_tasks = _q_ceo_tasks_full()
    if df_tasks.empty:
        st.info("No CEO tasks recorded yet.")
        return

    df_hours = (
        df_tasks.groupby("task_type", as_index=False).agg(
            total_estimated=("estimated_hours", "sum"),
            total_actual=("actual_hours", "sum"),
            task_count=("task_type", "count"),
            automatable=("ai_automatable", "sum"),
        )
    )

    fig_hours = px.bar(
        df_hours, x="task_type", y="total_estimated",
        color="automatable", color_continuous_scale="RdYlGn_r",
        title="CEO Hours by Task Type (color = # AI-automatable tasks)",
        labels={"total_estimated": "Estimated Hours", "task_type": "Task Type"},
    )
    apply_dark_theme(fig_hours).update_layout(height=400)
    st.plotly_chart(fig_hours, use_container_width=True)

    st.markdown("---")
    st.subheader("🤖 AI Automation Opportunity")

    total_hours = float(df_tasks["estimated_hours"].sum())
    auto_hours = float(df_tasks.loc[df_tasks["ai_automatable"] == 1, "estimated_hours"].sum())
    automation_pct = (auto_hours / total_hours * 100) if total_hours > 0 else 0.0

    a1, a2, a3 = st.columns(3)
    a1.metric("Total CEO Hours (est.)", f"{total_hours:.0f}h")
    a2.metric("AI-Automatable Hours",   f"{auto_hours:.0f}h")
    with a3:
        fig_auto = kpi_gauge(
            automation_pct,
            KPI_TARGETS["ceo_time_reduction_target"] * 100,
            "Automation Potential (%)",
        )
        st.plotly_chart(fig_auto, use_container_width=True)

    st.markdown("##### Tasks AI Can Handle")
    df_auto = (
        df_tasks[df_tasks["ai_automatable"] == 1]
        .sort_values("estimated_hours", ascending=False)
        .head(15)
    )
    priority_emoji = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢"}
    for task in df_auto.itertuples(index=False):
        st.markdown(
            f"{priority_emoji.get(task.priority, '⚪')} **[{task.task_type}]** "
            f"{task.description} — Est: {task.estimated_hours}h | Status: {task.status}"
        )

    st.markdown("---")
    st.subheader("📊 Task Status Overview")
    df_status = (
        df_tasks.groupby(["status", "priority"], as_index=False)
        .size().rename(columns={"size": "count"})
    )
    fig_status = px.sunburst(
        df_status, path=["status", "priority"], values="count",
        title="CEO Tasks by Status & Priority",
        color="count", color_continuous_scale="Tealgrn",
    )
    apply_dark_theme(fig_status).update_layout(height=450)
    st.plotly_chart(fig_status, use_container_width=True)


def _tab_decisions(today: date) -> None:
    st.subheader("🧠 AI Decision Support")
    st.markdown(
        "Ask the AI for data-backed recommendations on any business decision. "
        "It has access to your full revenue operations context."
    )

    decision_type = st.selectbox("Decision Category", (
        "Custom Question",
        "Should we attend this conference?",
        "Is this rep ready for promotion?",
        "Should we expand into a new state?",
        "Pricing strategy for a case type",
        "Resource allocation for next quarter",
    ), key="dec_type")

    question = ""
    if decision_type == "Custom Question":
        question = st.text_area(
            "Your Question", height=100, max_chars=2_000,
            placeholder="e.g., 'Should we hire a 6th sales rep given current pipeline?'",
            key="dec_custom",
        )
    elif decision_type == "Should we attend this conference?":
        conf = st.text_input("Conference Name", max_chars=200,
                             placeholder="e.g., Mass Torts Made Perfect 2025",
                             key="dec_conf").strip()
        if conf:
            question = f"Should we attend {conf}? Consider our historical conference ROI data."
    elif decision_type == "Is this rep ready for promotion?":
        rep = st.selectbox("Select Rep", [r["name"] for r in SALES_REPS], key="dec_rep")
        question = f"Is {rep} ready for promotion? Analyze their performance data."
    elif decision_type == "Should we expand into a new state?":
        state = st.text_input("Target State", max_chars=50,
                              placeholder="e.g., Colorado", key="dec_state").strip()
        if state:
            question = f"Should we expand operations into {state}? Analyze our current geographic distribution."
    elif decision_type == "Pricing strategy for a case type":
        case = st.selectbox("Case Type", (
            "Personal Injury", "Medical Malpractice", "Auto Accident",
            "Workers Compensation", "Product Liability",
        ), key="dec_case")
        question = f"What should our pricing strategy be for {case} cases?"
    else:
        question = "How should we allocate resources for next quarter?"

    if st.button("🤖 Get AI Recommendation", type="primary",
                 use_container_width=True, key="btn_ai_reco"):
        if not question.strip():
            st.warning("Please enter a question.")
            return

        cases, value = _q_open_pipeline_total()
        thirty_days_ago = (today - timedelta(days=30)).isoformat()
        rep_perf = _q_rep_perf_window(thirty_days_ago)
        conf_roi = _q_top_conferences()
        state_dist = _q_state_distribution()

        context = (
            f"BUSINESS CONTEXT:\n"
            f"- Company: Pre-settlement legal funding (non-recourse advances)\n"
            f"- Active Pipeline: {cases} cases worth ${value:,.0f}\n"
            f"- Team Size: {len(SALES_REPS)} reps\n\n"
            f"REP PERFORMANCE (Last 30 Days):\n{rep_perf.to_string(index=False)}\n\n"
            f"TOP CONFERENCES BY ROI:\n{conf_roi.to_string(index=False)}\n\n"
            f"GEOGRAPHIC DISTRIBUTION (Top 10 States):\n{state_dist.to_string(index=False)}\n"
        )
        prompt = (
            f"QUESTION: {question}\n\n{context}\n\n"
            "Provide:\n"
            "1. **Recommendation** (clear yes/no/conditional with reasoning)\n"
            "2. **Supporting Data** (reference the numbers above)\n"
            "3. **Risk Factors** (what could go wrong)\n"
            "4. **Financial Impact Estimate** (rough numbers)\n"
            "5. **Implementation Steps** (if recommended)\n"
            "6. **Timeline** (when to expect results)"
        )
        try:
            with st.spinner("Analyzing data and generating recommendation..."):
                recommendation = generate_response(
                    "You are a strategic advisor to the CEO of a pre-settlement "
                    "legal funding company. Provide data-backed, specific "
                    "recommendations. Be direct and actionable.",
                    prompt,
                )
        except Exception:
            log.exception("AI recommendation failed")
            st.error("Failed to generate recommendation. Check logs / API key.")
            return

        st.markdown("---")
        st.markdown("### 📋 AI Recommendation")
        st.markdown(recommendation)


def _tab_hiring(today: date, team_avg_kpi: float) -> None:
    st.subheader("👥 Hiring & Coaching Intelligence")
    st.markdown("##### 🚩 Coaching Flags")

    cutoff_30 = (today - timedelta(days=30)).isoformat()
    cutoff_7  = (today - timedelta(days=7)).isoformat()
    df_coach  = _q_coaching(cutoff_30, cutoff_7)

    if df_coach.empty:
        st.info("Not enough rep performance data yet.")
    else:
        for rep in df_coach.itertuples(index=False):
            kpi_30 = rep.avg_kpi_30d or 0
            kpi_7  = rep.avg_kpi_7d  or 0
            low_days = rep.low_kpi_days or 0
            total = rep.total_days or 0
            trend = kpi_7 - kpi_30

            if kpi_30 < 40 or (total and low_days > total * 0.5):
                flag = "🔴 HIGH RISK"
                action = "Immediate 1:1 required. Review call recordings. Consider PIP."
            elif kpi_30 < 60 or trend < -10:
                flag = "🟡 WATCH"
                action = "Schedule coaching session. Review objection handling. Pair with top performer."
            else:
                flag = "🟢 ON TRACK"
                action = "Continue current approach. Consider for mentorship role."

            trend_emoji = "📈" if trend > 0 else "📉" if trend < 0 else "➡️"
            safe_key = "".join(c if c.isalnum() else "_" for c in rep.rep_name)

            with st.expander(f"{flag} — {rep.rep_name} (30d KPI: {kpi_30})"):
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("30-Day KPI", f"{kpi_30}/100")
                c2.metric("7-Day KPI", f"{kpi_7}/100", delta=f"{trend:+.1f}")
                c3.metric("Low-Performance Days", f"{low_days}/{total}")
                c4.metric("Trend", f"{trend_emoji} {trend:+.1f}")
                st.markdown(f"**Recommended Action:** {action}")

                if st.button(
                    f"🤖 Generate Coaching Plan for {rep.rep_name}",
                    key=f"coach_btn_{safe_key}",
                ):
                    direction = ("improving" if trend > 0
                                 else "declining" if trend < 0 else "flat")
                    try:
                        with st.spinner("Generating personalized coaching plan..."):
                            plan = generate_response(
                                "You are the VP of Sales at a pre-settlement funding company.",
                                (f"Generate a 2-week coaching plan for {rep.rep_name}:\n"
                                 f"- 30-day avg KPI: {kpi_30}/100\n"
                                 f"- 7-day avg KPI: {kpi_7}/100\n"
                                 f"- Low performance days: {low_days} out of {total}\n"
                                 f"- Trend: {direction}\n\n"
                                 "Include:\n"
                                 "1. Root cause diagnosis (3 likely issues)\n"
                                 "2. Daily coaching activities for 2 weeks\n"
                                 "3. Specific skills to develop\n"
                                 "4. Metrics to track improvement\n"
                                 "5. Escalation criteria if no improvement"),
                            )
                        st.markdown(plan)
                    except Exception:
                        log.exception("Coaching plan generation failed")
                        st.error("Failed to generate coaching plan.")

    st.markdown("---")
    st.subheader("📊 Hiring Capacity Analysis")

    _, total_pipeline_value = _q_open_pipeline_total()
    team_size = len(SALES_REPS)
    avg_pipe = total_pipeline_value / team_size if team_size else 0.0

    h1, h2, h3 = st.columns(3)
    h1.metric("Current Team Size", team_size)
    h2.metric("Pipeline / Rep", f"${avg_pipe:,.0f}")
    h3.metric("Avg Team KPI", f"{team_avg_kpi}/100")

    if avg_pipe > _CAPACITY_THRESHOLD_USD:
        st.warning(
            f"⚠️ Pipeline per rep (${avg_pipe:,.0f}) exceeds threshold "
            f"(${_CAPACITY_THRESHOLD_USD:,.0f}). **Consider hiring an additional rep.**"
        )
    else:
        st.success(
            f"✅ Pipeline per rep (${avg_pipe:,.0f}) is within capacity. "
            f"Focus on improving existing rep performance before hiring."
        )


def _tab_weekly(today: date) -> None:
    st.subheader("📅 Weekly Report Generator")
    st.markdown("Auto-generate a formatted weekly check-in report for leadership meetings.")

    period = st.selectbox(
        "Report Period",
        ("This Week", "Last Week", "Last 2 Weeks", "This Month"),
        key="weekly_period",
    )
    days_map = {"This Week": 7, "Last Week": 7, "Last 2 Weeks": 14, "This Month": 30}
    days = days_map[period]
    cutoff = (today - timedelta(days=days)).isoformat()

    if not st.button("📊 Generate Weekly Report", type="primary",
                     use_container_width=True, key="btn_weekly_report"):
        return

    funded, deals_funded = _q_weekly_revenue(cutoff)
    new_sub = _q_count_cases_submitted_since(cutoff)
    rep_summary = _q_weekly_rep_summary(cutoff)
    stalled_count, stalled_value = _q_stalled_summary()
    conf_pending = _q_conf_leads_pending()

    report_data = (
        f"PERIOD: {period} ({cutoff} to {today.isoformat()})\n\n"
        f"REVENUE:\n"
        f"- Funded: ${funded:,.0f}\n"
        f"- Deals Funded: {deals_funded}\n"
        f"- New Submissions: {new_sub}\n\n"
        f"TEAM PERFORMANCE:\n{rep_summary.to_string(index=False)}\n\n"
        f"PIPELINE HEALTH:\n"
        f"- Stalled Deals: {stalled_count} (${stalled_value:,.0f})\n"
        f"- Conference Leads Pending Follow-Up: {conf_pending}\n\n"
        f"KPI TARGETS:\n"
        f"- Daily Calls/Rep: {KPI_TARGETS['daily_calls_per_rep']}\n"
        f"- Daily Emails/Rep: {KPI_TARGETS['daily_emails_per_rep']}\n"
        f"- Weekly Meetings/Rep: {KPI_TARGETS['weekly_meetings_per_rep']}\n"
        f"- Pipeline Conversion: {KPI_TARGETS['pipeline_conversion_rate']*100:.0f}%\n"
        f"- Conference Follow-Up: {KPI_TARGETS['post_conference_followup_rate']*100:.0f}%\n"
    )

    try:
        with st.spinner("Generating weekly report..."):
            report = generate_response(
                "You are the Revenue Operations manager preparing the weekly "
                "leadership report for a pre-settlement legal funding company.",
                (f"Generate a professional weekly report from this data:\n\n{report_data}\n\n"
                 "Format it as:\n"
                 "1. **Executive Summary** (3 sentences max)\n"
                 "2. **Revenue Performance** (vs targets, trends)\n"
                 "3. **Team Scoreboard** (rank reps, highlight top/bottom)\n"
                 "4. **Pipeline Health** (stalled deals, conversion, risks)\n"
                 "5. **Conference & Marketing** (lead status, follow-up compliance)\n"
                 "6. **Action Items for Next Week** (3-5 specific items with owners)\n"
                 "7. **Decisions Needed from CEO** (list any blockers requiring approval)"),
            )
    except Exception:
        log.exception("Weekly report generation failed")
        st.error("Failed to generate weekly report. Check logs / API key.")
        return

    st.markdown("### 📋 Weekly Leadership Report")
    st.markdown(f"*Period: {period} | Generated: {today.isoformat()}*")
    st.markdown("---")
    st.markdown(report)

    # Downloadable artifact for the CEO.
    download_payload = (
        f"# Weekly Leadership Report\n"
        f"**Period:** {period}  \n"
        f"**Generated:** {datetime.now().isoformat(timespec='seconds')}\n\n"
        f"---\n\n{report}\n\n"
        f"---\n\n## Underlying Data\n\n```\n{report_data}\n```\n"
    )
    st.download_button(
        "⬇️ Download Report (Markdown)",
        data=download_payload.encode("utf-8"),
        file_name=f"weekly_report_{today.isoformat()}.md",
        mime="text/markdown",
        use_container_width=True,
        key="dl_weekly_report",
    )

    with st.expander("📊 View Raw Data"):
        st.markdown("##### Rep Performance")
        st.dataframe(rep_summary, use_container_width=True, hide_index=True)


# ─────────────────────────────────────────────────────────────
# PUBLIC ENTRY POINT
# ─────────────────────────────────────────────────────────────
def render() -> None:
    """Streamlit entry point for Module 5 — CEO Decision Briefing."""
    st.title("👔 CEO Decision Briefing")
    st.caption(
        "AI-powered executive intelligence — surfacing what matters most "
        "and reducing CEO workload."
    )

    today = datetime.now().date()

    # Compute shared metrics ONCE (cached) so every tab references the same numbers.
    try:
        metrics = _compute_week_metrics(today)
    except Exception:
        log.exception("Failed to compute weekly metrics")
        st.error(
            "Unable to load CEO briefing data. Please verify the database is "
            "initialized (`python -m data.generate_synthetic_data`)."
        )
        return

    tab_briefing, tab_workload, tab_decisions, tab_hiring, tab_weekly = st.tabs([
        "📊 Weekly Briefing",
        "⏱️ Workload Analysis",
        "🧠 Decision Support",
        "👥 Hiring & Coaching",
        "📅 Weekly Report Generator",
    ])

    with tab_briefing:
        _tab_briefing(today, metrics)
    with tab_workload:
        _tab_workload()
    with tab_decisions:
        _tab_decisions(today)
    with tab_hiring:
        _tab_hiring(today, metrics.team_avg_kpi)
    with tab_weekly:
        _tab_weekly(today)


__all__ = ["render"]