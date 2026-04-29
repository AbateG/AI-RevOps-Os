"""
Module 3 — Pipeline & Accountability Dashboard
==============================================
"Omniscient Pipeline Dashboard" — single source of truth for revenue ops.

KPI: Sales dashboards live within 21 days.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Final

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import (
    KPI_TARGETS, PIPELINE_STAGES,
    SOP_STATUS_ACTIVE, SOP_STATUS_REVIEW, SOP_STATUS_DRAFT,
    STATUS_EMOJIS,
)
from utils.charts import (
    apply_dark_theme, kpi_gauge, pipeline_funnel, rep_scorecard,
    stalled_deals_table, time_series,
)
from utils.db import query_df

log = logging.getLogger(__name__)

_CACHE_TTL: Final[int] = 60

_FUNDED_STAGES: Final[tuple[str, ...]] = ("Funded", "Repayment Received")
_DAY_ORDER: Final[tuple[str, ...]] = ("Mon", "Tue", "Wed", "Thu", "Fri")
_DAYS_MAP: Final[dict[str, int]] = {
    "Last 7 Days": 7, "Last 14 Days": 14, "Last 30 Days": 30, "Last 90 Days": 90,
}


def _scalar(df: pd.DataFrame, col: str, default: Any = 0) -> Any:
    if df is None or df.empty or col not in df.columns:
        return default
    v = df[col].iloc[0]
    return default if pd.isna(v) else v


# ─────────────────────────────────────────────────────────────
# CACHED PARAMETERIZED QUERIES
# ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_pipeline_value() -> float:
    placeholders = ",".join("?" * len(_FUNDED_STAGES))
    df = query_df(
        f"SELECT COALESCE(SUM(funding_amount_requested), 0) AS total "
        f"FROM cases WHERE pipeline_stage NOT IN ({placeholders})",
        _FUNDED_STAGES,
    )
    return float(_scalar(df, "total", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_revenue_since(cutoff_iso: str) -> float:
    df = query_df(
        "SELECT COALESCE(SUM(funding_amount_approved), 0) AS total "
        "FROM cases WHERE date_funded >= ?",
        (cutoff_iso,),
    )
    return float(_scalar(df, "total", 0.0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_active_cases() -> int:
    placeholders = ",".join("?" * len(_FUNDED_STAGES))
    df = query_df(
        f"SELECT COUNT(*) AS cnt FROM cases "
        f"WHERE pipeline_stage NOT IN ({placeholders})",
        _FUNDED_STAGES,
    )
    return int(_scalar(df, "cnt", 0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_stalled() -> int:
    return int(_scalar(query_df("SELECT COUNT(*) AS cnt FROM cases WHERE is_stalled = 1"), "cnt", 0))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_conversion_90d() -> float:
    placeholders = ",".join("?" * len(_FUNDED_STAGES))
    df = query_df(
        f"SELECT CAST(SUM(CASE WHEN pipeline_stage IN ({placeholders}) "
        f"                     THEN 1 ELSE 0 END) AS FLOAT) "
        f"       / NULLIF(COUNT(*), 0) AS rate "
        f"FROM cases WHERE date_submitted >= date('now', '-90 days')",
        _FUNDED_STAGES,
    )
    return float(_scalar(df, "rate", 0.0) or 0.0)


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_funnel() -> pd.DataFrame:
    return query_df(
        "SELECT pipeline_stage, COUNT(*) AS count, "
        "       COALESCE(SUM(funding_amount_requested), 0) AS total_value "
        "FROM cases GROUP BY pipeline_stage"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_case_type_breakdown() -> pd.DataFrame:
    return query_df(
        "SELECT case_type, pipeline_stage, COUNT(*) AS count "
        "FROM cases GROUP BY case_type, pipeline_stage LIMIT 100"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_rep_aggregate(cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, "
        "       ROUND(AVG(calls_made), 1)     AS calls_made, "
        "       ROUND(AVG(emails_sent), 1)    AS emails_sent, "
        "       ROUND(AVG(meetings_held), 1)  AS meetings_held, "
        "       SUM(deals_closed)             AS total_deals, "
        "       ROUND(SUM(revenue_closed), 2) AS total_revenue, "
        "       ROUND(AVG(kpi_score), 1)      AS avg_kpi_score "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name ORDER BY avg_kpi_score DESC LIMIT 50",
        (cutoff_iso,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_rep_detail(rep_name: str, cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT performance_date, calls_made, emails_sent, "
        "       meetings_held, kpi_score, revenue_closed "
        "FROM rep_performance WHERE rep_name = ? AND performance_date >= ? "
        "ORDER BY performance_date",
        (rep_name, cutoff_iso),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_daily_team() -> pd.DataFrame:
    return query_df(
        "SELECT performance_date, "
        "       SUM(calls_made)          AS total_calls, "
        "       SUM(emails_sent)         AS total_emails, "
        "       SUM(meetings_held)       AS total_meetings, "
        "       SUM(new_leads_generated) AS total_leads, "
        "       ROUND(SUM(revenue_closed), 0) AS total_revenue "
        "FROM rep_performance "
        "WHERE performance_date >= date('now', '-90 days') "
        "GROUP BY performance_date ORDER BY performance_date"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_heatmap() -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, "
        "       CASE CAST(strftime('%w', performance_date) AS INTEGER) "
        "            WHEN 0 THEN 'Sun' WHEN 1 THEN 'Mon' WHEN 2 THEN 'Tue' "
        "            WHEN 3 THEN 'Wed' WHEN 4 THEN 'Thu' WHEN 5 THEN 'Fri' "
        "            WHEN 6 THEN 'Sat' END AS day_of_week, "
        "       ROUND(AVG(kpi_score), 1) AS avg_kpi "
        "FROM rep_performance WHERE performance_date >= date('now', '-30 days') "
        "GROUP BY rep_name, day_of_week"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_underperformers(cutoff_iso: str) -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, ROUND(AVG(kpi_score), 1) AS avg_kpi, "
        "       SUM(calls_made)    AS total_calls, "
        "       SUM(emails_sent)   AS total_emails, "
        "       SUM(meetings_held) AS total_meetings "
        "FROM rep_performance WHERE performance_date >= ? "
        "GROUP BY rep_name HAVING AVG(kpi_score) < 50 "
        "ORDER BY avg_kpi ASC",
        (cutoff_iso,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_stalled_table() -> pd.DataFrame:
    return query_df(
        "SELECT c.case_id, "
        "       a.first_name || ' ' || a.last_name AS attorney, "
        "       a.firm_name, c.case_type, c.pipeline_stage, "
        "       c.days_in_current_stage AS days_stalled, "
        "       c.funding_amount_requested AS value, "
        "       c.priority_flag, c.assigned_rep "
        "FROM cases c JOIN attorneys a ON c.attorney_id = a.attorney_id "
        "WHERE c.is_stalled = 1 "
        "ORDER BY c.funding_amount_requested DESC LIMIT 15"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_followup_compliance() -> pd.DataFrame:
    return query_df(
        "SELECT rep_name, COUNT(*) AS total_required, "
        "       SUM(CASE WHEN follow_up_required = 1 "
        "                 AND follow_up_date < date('now') "
        "                THEN 1 ELSE 0 END) AS overdue "
        "FROM sales_activities WHERE follow_up_required = 1 "
        "GROUP BY rep_name LIMIT 50"
    )


# ─────────────────────────────────────────────────────────────
# HEADER KPIs
# ─────────────────────────────────────────────────────────────
def _render_header(thirty_days_ago: str) -> None:
    pipe = _q_pipeline_value()
    rev = _q_revenue_since(thirty_days_ago)
    active = _q_active_cases()
    stalled = _q_stalled()
    conv = _q_conversion_90d()

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("💰 Active Pipeline", f"${pipe:,.0f}")
    c2.metric("📈 Revenue (30d)", f"${rev:,.0f}")
    c3.metric("📂 Active Cases", f"{active:,}")
    c4.metric(
        "🚨 Stalled Deals", f"{stalled}",
        delta=(f"-{stalled}" if stalled > 0 else "0"), delta_color="inverse",
    )
    c5.metric(
        "🎯 Conversion Rate", f"{conv * 100:.1f}%",
        delta=f"Target: {KPI_TARGETS['pipeline_conversion_rate'] * 100:.0f}%",
    )


# ─────────────────────────────────────────────────────────────
# TABS
# ─────────────────────────────────────────────────────────────
def _tab_funnel() -> None:
    st.subheader("Pipeline Funnel — Lead to Funding")
    df = _q_funnel()
    if df.empty:
        st.info("No pipeline data available.")
        return

    stage_order = {s: i for i, s in enumerate(PIPELINE_STAGES)}
    df = df.assign(order=df["pipeline_stage"].map(stage_order)).sort_values("order")

    col_funnel, col_breakdown = st.columns([3, 2])
    with col_funnel:
        st.plotly_chart(pipeline_funnel(df), use_container_width=True)
    with col_breakdown:
        st.markdown("##### Stage Breakdown")
        for row in df.itertuples(index=False):
            st.markdown(f"**{row.pipeline_stage}**: {row.count} cases (${row.total_value:,.0f})")

        st.markdown("---")
        st.markdown("##### Stage-to-Stage Conversion")
        rows = list(df.itertuples(index=False))
        for i in range(len(rows) - 1):
            cur, nxt = rows[i], rows[i + 1]
            if cur.count <= 0:
                continue
            conv = nxt.count / cur.count * 100
            emoji = "🟢" if conv > 60 else "🟡" if conv > 40 else "🔴"
            st.markdown(f"{emoji} {cur.pipeline_stage} → {nxt.pipeline_stage}: **{conv:.0f}%**")

    st.markdown("---")
    st.subheader("Pipeline by Case Type")
    df_ct = _q_case_type_breakdown()
    if not df_ct.empty:
        fig = px.sunburst(
            df_ct, path=["case_type", "pipeline_stage"], values="count",
            color="count", color_continuous_scale="Tealgrn",
            title="Cases by Type & Stage",
        )
        apply_dark_theme(fig).update_layout(height=500)
        st.plotly_chart(fig, use_container_width=True)


def _tab_reps(today) -> None:
    st.subheader("Sales Rep Performance Scorecards")
    period = st.selectbox(
        "Performance Period", list(_DAYS_MAP),
        index=2, key="reps_period",
    )
    cutoff = (today - timedelta(days=_DAYS_MAP[period])).isoformat()

    df = _q_rep_aggregate(cutoff)
    if df.empty:
        st.info("No rep performance data in this window.")
        return

    g1, g2, g3 = st.columns(3)
    g1.plotly_chart(
        kpi_gauge(float(df["calls_made"].mean()), KPI_TARGETS["daily_calls_per_rep"], "Avg Daily Calls"),
        use_container_width=True,
    )
    g2.plotly_chart(
        kpi_gauge(float(df["emails_sent"].mean()), KPI_TARGETS["daily_emails_per_rep"], "Avg Daily Emails"),
        use_container_width=True,
    )
    g3.plotly_chart(
        kpi_gauge(float(df["meetings_held"].mean()),
                  KPI_TARGETS["weekly_meetings_per_rep"] / 5, "Avg Daily Meetings"),
        use_container_width=True,
    )

    st.plotly_chart(rep_scorecard(df), use_container_width=True)

    st.markdown("---")
    st.subheader("Individual Rep Details")
    for row in df.itertuples(index=False):
        kpi = row.avg_kpi_score or 0
        emoji = "🟢" if kpi >= 75 else "🟡" if kpi >= 50 else "🔴"
        with st.expander(
            f"{emoji} **{row.rep_name}** — KPI: {kpi}/100 | "
            f"Revenue: ${(row.total_revenue or 0):,.0f} | Deals: {row.total_deals or 0}"
        ):
            detail = _q_rep_detail(row.rep_name, cutoff)
            if detail.empty:
                st.caption("No daily records.")
                continue
            fig = time_series(
                detail, "performance_date", "kpi_score",
                f"{row.rep_name} — Daily KPI Score", color="#1B6B93",
            )
            st.plotly_chart(fig, use_container_width=True)


def _tab_activity() -> None:
    st.subheader("Team Activity Trends")
    df = _q_daily_team()
    if df.empty:
        st.info("No activity data available.")
        return

    metric_choice = st.selectbox(
        "Select Metric",
        ["total_calls", "total_emails", "total_meetings", "total_leads", "total_revenue"],
        format_func=lambda x: x.replace("total_", "").replace("_", " ").title(),
        key="activity_metric",
    )
    title = f"Daily {metric_choice.replace('total_', '').replace('_', ' ').title()}"
    st.plotly_chart(
        time_series(df, "performance_date", metric_choice, title),
        use_container_width=True,
    )

    st.markdown("---")
    st.subheader("Activity Heatmap by Rep & Day")
    df_h = _q_heatmap()
    if df_h.empty:
        return

    pivot = df_h.pivot(index="rep_name", columns="day_of_week", values="avg_kpi")
    pivot = pivot.reindex(columns=[d for d in _DAY_ORDER if d in pivot.columns])
    fig = px.imshow(
        pivot, color_continuous_scale="Tealgrn",
        title="Average KPI Score by Rep & Day of Week",
        labels=dict(color="KPI Score"),
    )
    apply_dark_theme(fig).update_layout(height=350)
    st.plotly_chart(fig, use_container_width=True)


def _tab_alerts(seven_days_ago: str) -> None:
    st.subheader("🚨 Automated Alerts & Flags")
    st.caption(
        "Alerts triggered when reps fall behind or deals stall — "
        "eliminating subjective performance reviews."
    )

    st.markdown("##### 🔴 Underperforming Reps (KPI < 50 this week)")
    df_under = _q_underperformers(seven_days_ago)
    if df_under.empty:
        st.success("✅ All reps above minimum KPI threshold this week.")
    else:
        for r in df_under.itertuples(index=False):
            st.error(
                f"**{r.rep_name}** — Avg KPI: {r.avg_kpi}/100 | "
                f"Calls: {r.total_calls} | Emails: {r.total_emails} | "
                f"Meetings: {r.total_meetings}\n\n"
                "**Action Required:** Schedule 1:1 coaching session. "
                "Review call recordings and outreach quality."
            )

    st.markdown("---")
    st.markdown("##### 🟡 Stalled High-Value Deals (>14 days in stage)")
    df_st = _q_stalled_table()
    if df_st.empty:
        st.success("✅ No stalled deals detected.")
    else:
        st.warning(f"⚠️ {len(df_st)} stalled deals detected. Top 15 by value shown below.")
        st.plotly_chart(stalled_deals_table(df_st), use_container_width=True)

    st.markdown("---")
    st.markdown("##### 📬 Follow-Up Compliance")
    df_fu = _q_followup_compliance()
    if df_fu.empty:
        st.caption("No follow-ups required at this time.")
        return
    for r in df_fu.itertuples(index=False):
        total = r.total_required or 0
        overdue = r.overdue or 0
        compliance = ((total - overdue) / total * 100) if total > 0 else 100.0
        emoji = "🟢" if compliance >= 90 else "🟡" if compliance >= 70 else "🔴"
        st.markdown(
            f"{emoji} **{r.rep_name}**: {compliance:.0f}% follow-up compliance "
            f"({overdue} overdue of {total})"
        )


def render() -> None:
    """Streamlit entry point — Module 3."""
    try:
        st.title("📊 Pipeline & Accountability Dashboard")
        st.caption("Real-time visibility into revenue operations — the single source of truth.")

        today = datetime.now().date()
        seven_days_ago = (today - timedelta(days=7)).isoformat()
        thirty_days_ago = (today - timedelta(days=30)).isoformat()

        _render_header(thirty_days_ago)

        st.divider()
        t1, t2, t3, t4 = st.tabs([
            "🔽 Pipeline Funnel", "👥 Rep Scorecards",
            "📈 Activity Trends", "🚨 Alerts & Flags",
        ])
        with t1: _tab_funnel()
        with t2: _tab_reps(today)
        with t3: _tab_activity()
        with t4: _tab_alerts(seven_days_ago)
    except Exception as exc:
        log.exception("Dashboard render failed")
        st.error("❌ Dashboard temporarily unavailable. Please try refreshing the page.")
        st.info("If the issue persists, regenerate the database from the sidebar.")


__all__ = ["render"]