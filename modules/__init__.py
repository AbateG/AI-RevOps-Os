"""
AI-RevOps-OS feature modules.

Each module exposes a `render()` function consumed by the Streamlit
multi-page entrypoint. Importing this package is side-effect free.
"""
from __future__ import annotations

__all__: list[str] = [
    "ceo_briefing",
    "conference_pipeline",
    "pipeline_dashboard",
    "sales_playbook",
    "sop_generator",
]

__version__ = "1.0.0"