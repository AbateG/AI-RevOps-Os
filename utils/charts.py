"""
Reusable Plotly chart components for AI-RevOps-OS dashboards.

All charts apply a unified dark theme via `apply_dark_theme()`.
Inputs are validated; missing/empty DataFrames return an "empty state"
placeholder figure so callers never have to special-case None/empty.
"""
from __future__ import annotations

from typing import Final, Iterable

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from config.settings import KPI_TARGETS, PIPELINE_STAGES

_FONT_FAMILY: Final[str] = "Inter, sans-serif"
_TEXT_COLOR:  Final[str] = "#FAFAFA"
_PRIMARY:     Final[str] = "#1B6B93"

_PRIORITY_COLOR: Final[dict[str, str]] = {
    "Critical": "rgba(255, 80, 80, 0.30)",
    "High":     "rgba(255, 200, 50, 0.30)",
    "Medium":   "rgba(100, 200, 255, 0.10)",
    "Normal":   "rgba(100, 200, 255, 0.10)",
    "Low":      "rgba(100, 200, 255, 0.05)",
}
_DEFAULT_ROW_COLOR: Final[str] = "rgba(100, 200, 255, 0.10)"


# ─────────────────────────────────────────────────────────────
# THEME
# ─────────────────────────────────────────────────────────────
def apply_dark_theme(fig: go.Figure) -> go.Figure:
    """Apply consistent dark theme. Mutates and returns the figure."""
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=_FONT_FAMILY, color=_TEXT_COLOR),
        margin=dict(l=40, r=40, t=50, b=40),
        legend=dict(
            bgcolor="rgba(26,31,46,0.8)",
            bordercolor="rgba(255,255,255,0.1)",
            borderwidth=1,
        ),
        hoverlabel=dict(font_family=_FONT_FAMILY),
    )
    return fig


def _empty_figure(title: str = "No data available") -> go.Figure:
    """Standard placeholder when input is empty."""
    fig = go.Figure()
    fig.add_annotation(
        text=title, x=0.5, y=0.5, xref="paper", yref="paper",
        showarrow=False, font=dict(size=14, color="rgba(250,250,250,0.5)"),
    )
    fig.update_layout(
        xaxis=dict(visible=False), yaxis=dict(visible=False), height=300,
    )
    return apply_dark_theme(fig)


def _require_columns(df: pd.DataFrame, cols: Iterable[str]) -> bool:
    """Return True if df is non-empty and contains all required columns."""
    if df is None or df.empty:
        return False
    missing = [c for c in cols if c not in df.columns]
    return not missing


# ─────────────────────────────────────────────────────────────
# CHARTS
# ─────────────────────────────────────────────────────────────
def pipeline_funnel(df_stages: pd.DataFrame) -> go.Figure:
    """Pipeline funnel chart — stages ordered per `PIPELINE_STAGES`."""
    if not _require_columns(df_stages, ("pipeline_stage", "count")):
        return _empty_figure("No pipeline data")

    stage_order = {stage: i for i, stage in enumerate(PIPELINE_STAGES)}
    df = (df_stages
          .assign(_order=df_stages["pipeline_stage"].map(stage_order))
          .sort_values("_order")
          .drop(columns="_order"))

    palette = px.colors.sequential.Tealgrn
    colors = [palette[i % len(palette)] for i in range(len(df))]

    fig = go.Figure(go.Funnel(
        y=df["pipeline_stage"], x=df["count"],
        textinfo="value+percent initial",
        marker=dict(color=colors,
                    line=dict(width=1, color="rgba(255,255,255,0.2)")),
        connector=dict(line=dict(color="rgba(255,255,255,0.1)", width=1)),
    ))
    fig.update_layout(title="Pipeline Funnel", height=500)
    return apply_dark_theme(fig)


def rep_scorecard(df_rep: pd.DataFrame) -> go.Figure:
    """Rep performance comparison — calls / emails / meetings vs targets."""
    required = ("rep_name", "calls_made", "emails_sent", "meetings_held")
    if not _require_columns(df_rep, required):
        return _empty_figure("No rep performance data")

    metrics = ("calls_made", "emails_sent", "meetings_held")
    targets = (
        KPI_TARGETS["daily_calls_per_rep"],
        KPI_TARGETS["daily_emails_per_rep"],
        KPI_TARGETS["weekly_meetings_per_rep"] / 5,
    )
    labels = ("Avg Daily Calls", "Avg Daily Emails", "Avg Daily Meetings")
    palette = px.colors.qualitative.Set2

    fig = go.Figure()
    for i, (metric, target, label) in enumerate(zip(metrics, targets, labels)):
        fig.add_trace(go.Bar(
            name=label,
            x=df_rep["rep_name"], y=df_rep[metric],
            marker_color=palette[i % len(palette)],
            hovertemplate=f"<b>%{{x}}</b><br>{label}: %{{y}}<extra></extra>",
        ))
        fig.add_hline(
            y=target, line_dash="dash",
            line_color="rgba(255,100,100,0.5)",
            annotation_text=f"{label} Target: {target:g}",
            annotation_position="top right",
        )

    fig.update_layout(
        title="Rep Performance vs. Targets",
        barmode="group",
        height=450,
        xaxis_title="Sales Rep",
        yaxis_title="Average Count",
    )
    return apply_dark_theme(fig)


def kpi_gauge(value: float, target: float, title: str) -> go.Figure:
    """Single KPI gauge with red/yellow/green zones around the target."""
    safe_target = float(target) if target and target > 0 else 1.0
    safe_value = float(value) if value is not None else 0.0
    axis_max = safe_target * 1.5

    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=round(safe_value, 1),
        delta={"reference": safe_target, "relative": False, "position": "bottom"},
        title={"text": title, "font": {"size": 14}},
        number={"font": {"size": 28}},
        gauge={
            "axis": {"range": [0, axis_max]},
            "bar": {"color": _PRIMARY},
            "steps": [
                {"range": [0,                safe_target * 0.6], "color": "rgba(255,80,80,0.3)"},
                {"range": [safe_target * 0.6, safe_target * 0.9], "color": "rgba(255,200,50,0.3)"},
                {"range": [safe_target * 0.9, axis_max],          "color": "rgba(80,200,120,0.3)"},
            ],
            "threshold": {
                "line": {"color": "white", "width": 2},
                "thickness": 0.75,
                "value": safe_target,
            },
        },
    ))
    fig.update_layout(height=250, margin=dict(l=20, r=20, t=60, b=20))
    return apply_dark_theme(fig)


def time_series(
    df: pd.DataFrame, date_col: str, value_col: str,
    title: str, color: str = _PRIMARY,
) -> go.Figure:
    """Time-series line chart with optional 7-day rolling average."""
    if not _require_columns(df, (date_col, value_col)):
        return _empty_figure(f"No {value_col} data")

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df[date_col], y=df[value_col],
        mode="lines+markers",
        name=value_col.replace("_", " ").title(),
        line=dict(color=color, width=2),
        marker=dict(size=4),
    ))
    if len(df) > 7:
        rolling = df[value_col].rolling(7, min_periods=1).mean()
        fig.add_trace(go.Scatter(
            x=df[date_col], y=rolling,
            mode="lines", name="7-Day Average",
            line=dict(color="rgba(255,200,50,0.7)", width=2, dash="dot"),
        ))

    fig.update_layout(
        title=title, height=350,
        xaxis_title="Date",
        yaxis_title=value_col.replace("_", " ").title(),
    )
    return apply_dark_theme(fig)


def stalled_deals_table(df: pd.DataFrame) -> go.Figure:
    """Visual table for stalled deals, color-coded by priority."""
    if df is None or df.empty:
        return _empty_figure("No stalled deals")

    # Per-row color (one entry per data row).
    if "priority_flag" in df.columns:
        row_colors = [
            _PRIORITY_COLOR.get(p, _DEFAULT_ROW_COLOR) for p in df["priority_flag"]
        ]
    else:
        row_colors = [_DEFAULT_ROW_COLOR] * len(df)

    # Plotly expects fill_color for cells as either a single color or
    # a list with one entry per COLUMN, where each entry can itself be
    # a list of per-row colors. Build that structure correctly:
    fill_color_per_column = [row_colors] * len(df.columns)

    fig = go.Figure(data=[go.Table(
        header=dict(
            values=[c.replace("_", " ").title() for c in df.columns],
            fill_color="#1A1F2E",
            align="left",
            font=dict(color="white", size=12),
            line_color="rgba(255,255,255,0.1)",
        ),
        cells=dict(
            values=[df[col].astype(object).tolist() for col in df.columns],
            fill_color=fill_color_per_column,
            align="left",
            font=dict(color="white", size=11),
            line_color="rgba(255,255,255,0.1)",
            height=30,
        ),
    )])
    fig.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0))
    return apply_dark_theme(fig)


__all__ = [
    "apply_dark_theme",
    "pipeline_funnel",
    "rep_scorecard",
    "kpi_gauge",
    "time_series",
    "stalled_deals_table",
]