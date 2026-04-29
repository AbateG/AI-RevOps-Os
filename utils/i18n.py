"""
Internationalization support for AI-RevOps-OS.
"""
from __future__ import annotations

import os
from typing import Any

# Default language
DEFAULT_LANG = os.environ.get("LANG", "en").split("_")[0]

# Translation dictionaries
_TRANSLATIONS = {
    "en": {
        "dashboard_title": "Pipeline & Accountability Dashboard",
        "sales_playbook_title": "AI Sales Playbook Engine",
        "conference_pipeline_title": "Conference Pipeline",
        "sop_generator_title": "Workflow & SOP Generator",
        "ceo_briefing_title": "CEO Decision Briefing",
        "error_generic": "An error occurred. Please try again.",
    },
    "es": {
        "dashboard_title": "Panel de Pipeline y Responsabilidad",
        "sales_playbook_title": "Motor de Playbook de Ventas IA",
        "conference_pipeline_title": "Pipeline de Conferencias",
        "sop_generator_title": "Generador de Flujo de Trabajo y SOP",
        "ceo_briefing_title": "Informe de Decisiones del CEO",
        "error_generic": "Ocurrió un error. Por favor, inténtelo de nuevo.",
    },
}


def gettext(key: str, lang: str | None = None) -> str:
    """Get translated text for the given key."""
    lang = lang or DEFAULT_LANG
    return _TRANSLATIONS.get(lang, _TRANSLATIONS["en"]).get(key, key)


def set_language(lang: str) -> None:
    """Set the default language."""
    global DEFAULT_LANG
    DEFAULT_LANG = lang