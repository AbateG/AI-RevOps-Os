"""
AI-RevOps-OS shared utilities.

Submodules:
    db          — SQLite connection helpers (parameterized, pooled, thread-safe).
    ai_engine   — Groq API wrapper with retries, fallback, and rate-limit awareness.
    charts      — Reusable Plotly chart components with a unified dark theme.
"""
from __future__ import annotations

__all__: list[str] = ["db", "ai_engine", "charts"]
__version__ = "1.0.0"