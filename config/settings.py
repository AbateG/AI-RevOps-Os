"""
AI-RevOps-OS — Global Configuration

Centralized, immutable, type-checked settings for the Pre-Settlement Funding
RevOps simulation. Loads secrets from environment (and optional .env file).

All paths are resolved relative to the project root, NOT the current working
directory, to prevent path-traversal and CWD-dependent bugs.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Final, Mapping

# Optional: load .env if python-dotenv is installed (silent fallback otherwise)
try:
    from dotenv import load_dotenv
    load_dotenv(override=False)
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────
# PATHS  (resolved once, immutable)
# ─────────────────────────────────────────────────────────────
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR:     Final[Path] = PROJECT_ROOT / "data"
DB_PATH:      Final[Path] = DATA_DIR / "revops.db"
PROMPTS_DIR:  Final[Path] = PROJECT_ROOT / "prompts"
LOGS_DIR:     Final[Path] = PROJECT_ROOT / "logs"

# Ensure runtime dirs exist (idempotent, safe).
for _d in (DATA_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ─────────────────────────────────────────────────────────────
# COMPANY SIMULATION
# ─────────────────────────────────────────────────────────────
COMPANY_NAME:     Final[str] = "Elysium Legal Funding"
COMPANY_TAGLINE:  Final[str] = "AI-Powered Revenue Operations for Pre-Settlement Funding"
COMPANY_INDUSTRY: Final[str] = "Pre-Settlement Legal Funding (Non-Recourse Advances)"

# ─────────────────────────────────────────────────────────────
# AI ENGINE  (Groq Free Tier)
# ─────────────────────────────────────────────────────────────
GROQ_API_KEY: Final[str] = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL:           Final[str] = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FALLBACK_MODEL:  Final[str] = os.environ.get("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
GROQ_MAX_TOKENS:      Final[int]   = int(os.environ.get("GROQ_MAX_TOKENS", "2048"))
GROQ_TEMPERATURE:     Final[float] = float(os.environ.get("GROQ_TEMPERATURE", "0.7"))
GROQ_TIMEOUT_SECONDS: Final[int]   = int(os.environ.get("GROQ_TIMEOUT_SECONDS", "30"))
GROQ_MAX_RETRIES:     Final[int]   = int(os.environ.get("GROQ_MAX_RETRIES", "3"))

AI_ENABLED: Final[bool] = bool(GROQ_API_KEY)
if not AI_ENABLED:
    logger.warning(
        "GROQ_API_KEY is not set. AI features will use offline/demo fallbacks. "
        "Export GROQ_API_KEY=... to enable Groq Llama models."
    )

# ─────────────────────────────────────────────────────────────
# DOMAIN PIPELINE
# ─────────────────────────────────────────────────────────────
PIPELINE_STAGES: Final[tuple[str, ...]] = (
    "Prospect Identified",
    "Attorney Contacted",
    "Meeting Scheduled",
    "Relationship Established",
    "Case Submitted",
    "Under Review",
    "Funding Approved",
    "Funded",
    "Repayment Received",
)

# Use MappingProxyType to make dicts read-only at runtime.
LEAD_TIERS: Final[Mapping[str, Mapping[str, object]]] = MappingProxyType({
    "Tier 1 - High Value": MappingProxyType({"min_cases": 10, "practice_areas": ("Personal Injury", "Medical Malpractice")}),
    "Tier 2 - Growth":     MappingProxyType({"min_cases": 5,  "practice_areas": ("Workers Comp", "Product Liability")}),
    "Tier 3 - Nurture":    MappingProxyType({"min_cases": 1,  "practice_areas": ("Slip & Fall", "Auto Accident")}),
    "Tier 4 - New":        MappingProxyType({"min_cases": 0,  "practice_areas": ("General Practice",)}),
})

CASE_TYPES: Final[tuple[str, ...]] = (
    "Personal Injury", "Medical Malpractice", "Auto Accident",
    "Slip & Fall", "Workers Compensation", "Product Liability",
    "Wrongful Death", "Premises Liability", "Dog Bite",
    "Trucking Accident", "Motorcycle Accident", "Pedestrian Accident",
)

CONFERENCE_NAMES: Final[tuple[str, ...]] = (
    "American Association for Justice (AAJ) Annual Convention",
    "Mass Torts Made Perfect (MTMP)",
    "National Trial Lawyers Summit",
    "Trial Lawyers University",
    "State Bar Annual Meeting",
    "ATLA Winter Convention",
    "Legal Marketing Association Conference",
    "Plaintiff Lawyers Conference",
)


@dataclass(frozen=True, slots=True)
class SalesRep:
    name: str
    role: str
    region: str


SALES_REPS: Final[tuple[SalesRep, ...]] = (
    SalesRep("Maria Santos",     "Senior Account Executive",   "Southeast"),
    SalesRep("James Chen",       "Account Executive",          "Northeast"),
    SalesRep("Priya Patel",      "Account Executive",          "West Coast"),
    SalesRep("Marcus Johnson",   "Junior Account Executive",   "Midwest"),
    SalesRep("Sofia Rodriguez",  "Business Development Rep",   "Southwest"),
)

# Backwards-compatible dict view (some callers expect dict[str, str])
SALES_REPS_DICTS: Final[tuple[Mapping[str, str], ...]] = tuple(
    MappingProxyType({"name": r.name, "role": r.role, "region": r.region}) for r in SALES_REPS
)

# ─────────────────────────────────────────────────────────────
# KPI TARGETS
# ─────────────────────────────────────────────────────────────
KPI_TARGETS: Final[Mapping[str, float]] = MappingProxyType({
    "daily_calls_per_rep":          25,
    "daily_emails_per_rep":         40,
    "weekly_meetings_per_rep":       8,
    "monthly_new_leads":             50,
    "pipeline_conversion_rate":      0.15,
    "post_conference_followup_rate": 0.95,
    "ceo_time_reduction_target":     0.50,
    "avg_funding_amount":         15_000,
    "avg_days_to_fund":              14,
    "sop_completion_target":         1.0,
    "dashboard_deploy_days":         21,
    "playbook_deploy_days":          30,
})

# ─────────────────────────────────────────────────────────────
# DOMAIN ENUMS / CONSTANTS
# ─────────────────────────────────────────────────────────────
# Task statuses
TASK_STATUS_PENDING: Final[str] = "Pending"
TASK_STATUS_IN_PROGRESS: Final[str] = "In Progress"
TASK_STATUS_COMPLETED: Final[str] = "Completed"
TASK_STATUSES: Final[tuple[str, ...]] = (TASK_STATUS_PENDING, TASK_STATUS_IN_PROGRESS, TASK_STATUS_COMPLETED)

# Priority levels
PRIORITY_CRITICAL: Final[str] = "Critical"
PRIORITY_HIGH: Final[str] = "High"
PRIORITY_MEDIUM: Final[str] = "Medium"
PRIORITY_LOW: Final[str] = "Low"
PRIORITY_LEVELS: Final[tuple[str, ...]] = (PRIORITY_CRITICAL, PRIORITY_HIGH, PRIORITY_MEDIUM, PRIORITY_LOW)

# SOP statuses
SOP_STATUS_DRAFT: Final[str] = "Draft"
SOP_STATUS_ACTIVE: Final[str] = "Active"
SOP_STATUS_REVIEW: Final[str] = "Review"
SOP_STATUSES: Final[tuple[str, ...]] = (SOP_STATUS_DRAFT, SOP_STATUS_ACTIVE, SOP_STATUS_REVIEW)

# Status emojis
STATUS_EMOJIS: Final[Mapping[str, str]] = MappingProxyType({
    SOP_STATUS_ACTIVE: "🟢",
    SOP_STATUS_REVIEW: "🟡",
    SOP_STATUS_DRAFT: "⚪",
})

# Conference lead statuses
LEAD_STATUS_HOT: Final[str] = "Hot"
LEAD_STATUS_WARM: Final[str] = "Warm"
LEAD_STATUS_COLD: Final[str] = "Cold"
LEAD_STATUSES: Final[tuple[str, ...]] = (LEAD_STATUS_HOT, LEAD_STATUS_WARM, LEAD_STATUS_COLD)

# Follow-up statuses
FOLLOWUP_STATUS_PENDING: Final[str] = "Pending"
FOLLOWUP_STATUS_CONTACTED: Final[str] = "Contacted"
FOLLOWUP_STATUS_COMPLETED: Final[str] = "Completed"
FOLLOWUP_STATUSES: Final[tuple[str, ...]] = (FOLLOWUP_STATUS_PENDING, FOLLOWUP_STATUS_CONTACTED, FOLLOWUP_STATUS_COMPLETED)

# ─────────────────────────────────────────────────────────────
# RUNTIME / FEATURE FLAGS
# ─────────────────────────────────────────────────────────────
DEBUG:           Final[bool] = os.environ.get("DEBUG", "false").lower() in {"1", "true", "yes"}
LOG_LEVEL:       Final[str]  = os.environ.get("LOG_LEVEL", "INFO").upper()
RANDOM_SEED:     Final[int]  = int(os.environ.get("RANDOM_SEED", "42"))
DB_BUSY_TIMEOUT: Final[int]  = int(os.environ.get("DB_BUSY_TIMEOUT_MS", "5000"))
DB_REGEN_RATE_LIMIT_SECONDS: Final[int] = 60
MAX_DB_GEN_ATTEMPTS: Final[int] = 2


def configure_logging() -> None:
    """Idempotent root-logger setup. Call once at app entry."""
    if logging.getLogger().handlers:
        return
    logging.basicConfig(
        level=LOG_LEVEL,
        format="%(asctime)s %(levelname)-7s %(name)s : %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


__all__ = [
    "PROJECT_ROOT", "DATA_DIR", "DB_PATH", "PROMPTS_DIR", "LOGS_DIR",
    "COMPANY_NAME", "COMPANY_TAGLINE", "COMPANY_INDUSTRY",
    "GROQ_API_KEY", "GROQ_MODEL", "GROQ_FALLBACK_MODEL",
    "GROQ_MAX_TOKENS", "GROQ_TEMPERATURE", "GROQ_TIMEOUT_SECONDS",
    "GROQ_MAX_RETRIES", "AI_ENABLED",
    "PIPELINE_STAGES", "LEAD_TIERS", "CASE_TYPES", "CONFERENCE_NAMES",
    "SalesRep", "SALES_REPS", "SALES_REPS_DICTS", "KPI_TARGETS",
    "TASK_STATUS_PENDING", "TASK_STATUS_IN_PROGRESS", "TASK_STATUS_COMPLETED", "TASK_STATUSES",
    "PRIORITY_CRITICAL", "PRIORITY_HIGH", "PRIORITY_MEDIUM", "PRIORITY_LOW", "PRIORITY_LEVELS",
    "SOP_STATUS_DRAFT", "SOP_STATUS_ACTIVE", "SOP_STATUS_REVIEW", "SOP_STATUSES",
    "STATUS_EMOJIS",
    "LEAD_STATUS_HOT", "LEAD_STATUS_WARM", "LEAD_STATUS_COLD", "LEAD_STATUSES",
    "FOLLOWUP_STATUS_PENDING", "FOLLOWUP_STATUS_CONTACTED", "FOLLOWUP_STATUS_COMPLETED", "FOLLOWUP_STATUSES",
    "DEBUG", "LOG_LEVEL", "RANDOM_SEED", "DB_BUSY_TIMEOUT",
    "DB_REGEN_RATE_LIMIT_SECONDS", "MAX_DB_GEN_ATTEMPTS",
    "configure_logging",
]