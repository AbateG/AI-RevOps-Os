"""
Module 2 — Conference-to-Cash Pipeline
======================================
Automated workflow for converting legal conference contacts into revenue.

KPI: 95%+ post-conference follow-up completion within 45 days.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Final

import pandas as pd
import plotly.express as px
import streamlit as st

from config.settings import CONFERENCE_NAMES, KPI_TARGETS
from utils.ai_engine import generate_followup_sequence, generate_response
from utils.charts import apply_dark_theme, kpi_gauge
from utils.db import query_df

log = logging.getLogger(__name__)

_CACHE_TTL: Final[int] = 60

_PRACTICE_AREAS: Final[tuple[str, ...]] = (
    "Personal Injury", "Medical Malpractice", "Auto Accident",
    "Workers Compensation", "Product Liability", "Wrongful Death",
    "Premises Liability", "Trucking Accident",
)
_STATUS_EMOJI: Final[dict[str, str]] = {
    "Completed": "✅", "In Progress": "🔄", "Upcoming": "📅",
}


def _scalar(df: pd.DataFrame, col: str, default: Any = 0) -> Any:
    if df is None or df.empty or col not in df.columns:
        return default
    val = df[col].iloc[0]
    return default if pd.isna(val) else val


def _safe_key(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(s))[:80]


# ─────────────────────────────────────────────────────────────
# CACHED, PARAMETERIZED QUERIES
# ─────────────────────────────────────────────────────────────
@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_all_conferences() -> pd.DataFrame:
    return query_df(
        "SELECT conference_id, conference_name, location, start_date, end_date, "
        "       total_leads_captured, total_meetings_booked, total_cost, "
        "       revenue_attributed, roi, status "
        "FROM conferences ORDER BY start_date DESC LIMIT 100"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_conference_leads(conference_id: int) -> pd.DataFrame:
    return query_df(
        "SELECT a.first_name || ' ' || a.last_name AS attorney, "
        "       a.firm_name, a.practice_area, "
        "       cl.interest_level, cl.follow_up_status, cl.days_since_event "
        "FROM conference_leads cl "
        "JOIN attorneys a ON cl.attorney_id = a.attorney_id "
        "WHERE cl.conference_id = ? "
        "ORDER BY CASE cl.interest_level "
        "         WHEN 'Hot' THEN 1 WHEN 'Warm' THEN 2 ELSE 3 END LIMIT 100",
        (int(conference_id),),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_followup_status_counts() -> pd.DataFrame:
    return query_df(
        "SELECT follow_up_status, COUNT(*) AS count "
        "FROM conference_leads GROUP BY follow_up_status"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_followup_metrics() -> dict[str, int]:
    total = int(_scalar(query_df("SELECT COUNT(*) AS cnt FROM conference_leads"), "cnt", 0))
    followed = int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM conference_leads WHERE follow_up_status != 'Pending'"
    ), "cnt", 0))
    overdue = int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM conference_leads "
        "WHERE follow_up_status = 'Pending' AND days_since_event > 7"
    ), "cnt", 0))
    on_time = int(_scalar(query_df(
        "SELECT COUNT(*) AS cnt FROM conference_leads "
        "WHERE follow_up_status != 'Pending' AND days_since_event <= 7"
    ), "cnt", 0))
    return {"total": total, "followed": followed, "overdue": overdue, "on_time": on_time}


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_hot_leads() -> pd.DataFrame:
    return query_df(
        "SELECT a.first_name || ' ' || a.last_name AS attorney, "
        "       a.firm_name, a.practice_area, a.state, "
        "       c.conference_name, cl.interest_level, cl.follow_up_status, "
        "       cl.days_since_event, cl.conversation_notes "
        "FROM conference_leads cl "
        "JOIN attorneys a   ON cl.attorney_id   = a.attorney_id "
        "JOIN conferences c ON cl.conference_id = c.conference_id "
        "WHERE cl.interest_level = 'Hot' "
        "  AND cl.follow_up_status IN ('Pending', 'Contacted') "
        "ORDER BY cl.days_since_event DESC LIMIT 20"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def _q_completed_roi() -> pd.DataFrame:
    return query_df(
        "SELECT conference_name, total_cost, revenue_attributed, roi, "
        "       total_leads_captured, total_meetings_booked "
        "FROM conferences WHERE status = 'Completed' ORDER BY roi DESC LIMIT 50"
    )


# ─────────────────────────────────────────────────────────────
# TAB RENDERERS
# ─────────────────────────────────────────────────────────────
def _tab_overview() -> None:
    st.subheader("Conference Portfolio")
    df = _q_all_conferences()
    if df.empty:
        st.info("No conferences recorded yet.")
        return

    completed = df[df["status"] == "Completed"]

    c1, c2, c3 = st.columns(3)
    c1.metric("Completed Events", len(completed))
    c2.metric("Total Leads Captured", int(completed["total_leads_captured"].sum()))
    avg_roi = float(completed["roi"].mean()) if not completed.empty else 0.0
    c3.metric("Avg ROI", f"{avg_roi:.0f}%")

    status_filter = st.multiselect(
        "Filter by Status",
        ["Completed", "In Progress", "Upcoming"],
        default=["Completed", "Upcoming"],
        key="conf_status_filter",
    )
    df_filtered = df[df["status"].isin(status_filter)]

    for conf in df_filtered.itertuples(index=False):
        emoji = _STATUS_EMOJI.get(conf.status, "")
        with st.expander(f"{emoji} {conf.conference_name} — {conf.location}"):
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Dates",   f"{conf.start_date} → {conf.end_date}")
            m2.metric("Leads",   conf.total_leads_captured)
            m3.metric("Meetings", conf.total_meetings_booked)
            m4.metric("Cost",    f"${conf.total_cost:,.0f}")
            m5.metric("Revenue", f"${conf.revenue_attributed:,.0f}")

            if conf.status == "Completed":
                df_leads = _q_conference_leads(conf.conference_id)
                if df_leads.empty:
                    st.caption("No leads captured for this event.")
                else:
                    st.dataframe(df_leads, use_container_width=True, hide_index=True)


def _tab_leads() -> None:
    st.subheader("Conference Lead Pipeline")
    df_status = _q_followup_status_counts()

    if not df_status.empty:
        fig = px.pie(
            df_status, names="follow_up_status", values="count",
            title="Follow-Up Status Distribution",
            color_discrete_sequence=px.colors.qualitative.Set2, hole=0.4,
        )
        st.plotly_chart(apply_dark_theme(fig), use_container_width=True)

    m = _q_followup_metrics()
    rate = (m["followed"] / m["total"]) if m["total"] > 0 else 0.0

    fg1, fg2 = st.columns(2)
    with fg1:
        gauge = kpi_gauge(
            rate * 100,
            KPI_TARGETS["post_conference_followup_rate"] * 100,
            "Follow-Up Completion Rate (%)",
        )
        st.plotly_chart(gauge, use_container_width=True)
    with fg2:
        st.markdown("##### Follow-Up SLA Status")
        st.metric("⚠️ Overdue (>7 days, no contact)", m["overdue"])
        st.metric("✅ Followed up within SLA", m["on_time"])

    st.markdown("---")
    st.markdown("##### 🔥 Hot Leads — Immediate Action Required")
    df_hot = _q_hot_leads()
    if df_hot.empty:
        st.success("✅ All hot leads have been processed.")
    else:
        st.dataframe(df_hot, use_container_width=True, hide_index=True)


def _tab_followup() -> None:
    st.subheader("✉️ AI Follow-Up Sequence Generator")
    st.markdown(
        "Generate a personalized, multi-touch follow-up sequence for any conference lead. "
        "Powered by the CEO's relationship-building methodology."
    )

    col_form, col_result = st.columns([1, 2])

    with col_form:
        attorney_name = st.text_input(
            "Attorney Name", max_chars=120,
            placeholder="e.g., Sarah Mitchell", key="fu_name",
        ).strip()
        conference = st.selectbox("Conference Met At", CONFERENCE_NAMES, key="fu_conf")
        practice_area = st.selectbox("Practice Area", _PRACTICE_AREAS, key="fu_area")
        interest = st.select_slider(
            "Interest Level", options=["Cold", "Warm", "Hot"],
            value="Warm", key="fu_interest",
        )
        notes = st.text_area(
            "Conversation Notes (optional)", max_chars=2_000,
            placeholder="e.g., 'Discussed their large PI caseload...'",
            key="fu_notes",
        ).strip()
        do_generate = st.button(
            "🤖 Generate Follow-Up Sequence",
            type="primary", use_container_width=True, key="btn_fu_gen",
        )

    with col_result:
        if not do_generate:
            return
        if not attorney_name:
            st.warning("Please enter an attorney name.")
            return

        try:
            with st.spinner("Generating personalized follow-up sequence..."):
                sequence = generate_followup_sequence(
                    attorney_name, conference, practice_area, interest
                )
        except Exception:
            log.exception("Follow-up sequence generation failed")
            st.error("Failed to generate follow-up sequence.")
            return

        st.markdown("### 📬 Your Follow-Up Sequence")
        st.markdown(sequence)

        if notes:
            st.markdown("---")
            st.markdown("### 🎯 Context-Enriched Adjustments")
            try:
                with st.spinner("Personalizing based on conversation notes..."):
                    enrichment = generate_response(
                        "You are a sales strategist for a pre-settlement funding company.",
                        (f"Given these notes from a conference meeting with "
                         f"{attorney_name} ({practice_area}):\n\n"
                         f"Notes: {notes}\n\n"
                         "Provide:\n"
                         "1. **Key Insight** — what this tells us about their needs\n"
                         "2. **Personalization Angles** — 3 specific references\n"
                         "3. **Risk Factors** — anything to be cautious about\n"
                         "4. **Recommended Urgency Level** — how quickly and why"),
                    )
                st.markdown(enrichment)
            except Exception:
                log.exception("Context enrichment failed")
                st.warning("Could not personalize — continuing without enrichment.")


def _tab_roi() -> None:
    st.subheader("📈 Conference ROI Analysis")
    df = _q_completed_roi()
    if df.empty:
        st.info("No completed conferences to analyze yet.")
        return

    fig_roi = px.bar(
        df, x="conference_name", y="roi",
        title="Conference ROI Comparison (%)",
        color="roi", color_continuous_scale="RdYlGn",
        labels={"roi": "ROI %", "conference_name": "Conference"},
    )
    apply_dark_theme(fig_roi).update_layout(height=400, xaxis_tickangle=-45)
    st.plotly_chart(fig_roi, use_container_width=True)

    fig_scatter = px.scatter(
        df, x="total_cost", y="revenue_attributed",
        size="total_leads_captured", color="roi",
        hover_data=["conference_name", "total_meetings_booked"],
        title="Cost vs. Revenue (bubble size = leads captured)",
        color_continuous_scale="Tealgrn",
        labels={"total_cost": "Total Cost ($)", "revenue_attributed": "Revenue ($)"},
    )
    st.plotly_chart(apply_dark_theme(fig_scatter), use_container_width=True)

    st.markdown("---")
    st.markdown("##### 💰 Cost Efficiency Metrics")
    for conf in df.itertuples(index=False):
        leads, meetings = conf.total_leads_captured or 0, conf.total_meetings_booked or 0
        cost = conf.total_cost or 0
        cpl = (cost / leads) if leads > 0 else 0
        cpm = (cost / meetings) if meetings > 0 else 0
        emoji = "🟢" if conf.roi > 100 else "🟡" if conf.roi > 0 else "🔴"
        st.markdown(
            f"{emoji} **{conf.conference_name}**: "
            f"CPL: ${cpl:,.0f} | Cost/Meeting: ${cpm:,.0f} | ROI: {conf.roi}%"
        )


def render() -> None:
    """Streamlit entry point — Module 2."""
    st.title("🤝 Conference-to-Cash Pipeline")
    st.caption(
        "Zero lead leakage. Every conference contact enters a personalized "
        "AI-driven nurture sequence."
    )

    tab1, tab2, tab3, tab4 = st.tabs([
        "📅 Conference Overview",
        "👤 Lead Management",
        "✉️ AI Follow-Up Generator",
        "📈 Conference ROI",
    ])
    with tab1: _tab_overview()
    with tab2: _tab_leads()
    with tab3: _tab_followup()
    with tab4: _tab_roi()


__all__ = ["render"]