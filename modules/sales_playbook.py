"""
Module 1 — AI Sales Playbook Engine
===================================
"CEO Doppelgänger" — codifies founder-led sales methodology into AI.

KPIs: Sales Playbook deployed within 30 days; ≥50% reduction in CEO
sales-management time within 90 days.
"""
from __future__ import annotations

import hashlib
import logging
from typing import Final, Literal

import streamlit as st

from config.settings import CASE_TYPES
from utils.ai_engine import generate_response, generate_sales_response

log = logging.getLogger(__name__)

Difficulty = Literal["Friendly", "Neutral", "Skeptical", "Hostile"]
Role = Literal["Attorney", "You"]

_MAX_HISTORY: Final[int] = 30  # safety cap on role-play turns
_MAX_INPUT_CHARS: Final[int] = 4_000


# ─────────────────────────────────────────────────────────────
# OBJECTION LIBRARY  (offline / demo-mode safe)
# ─────────────────────────────────────────────────────────────
COMMON_OBJECTIONS: Final[dict[str, tuple[str, ...]]] = {
    "Rate Concerns": (
        "Your rates are too high compared to other funding companies.",
        "My clients can't afford the interest on top of their financial stress.",
        "I've seen companies offering lower rates — why should I choose you?",
    ),
    "Trust & Reputation": (
        "I've had bad experiences with other funding companies in the past.",
        "How do I know your company won't harass my clients?",
        "I don't refer clients to funding companies — it reflects poorly on my practice.",
    ),
    "Process & Timing": (
        "Your application process takes too long — my clients need funds now.",
        "I don't have time to deal with the paperwork involved.",
        "The last company I worked with kept bothering my office for case updates.",
    ),
    "Ethical / Client Welfare": (
        "I'm worried pre-settlement funding will incentivize my client to settle too quickly.",
        "Is this really in my client's best interest?",
        "I'd rather my clients wait for a fair settlement than take an advance.",
    ),
    "Competitive": (
        "We already work with another funding company and don't need another.",
        "What makes you different from every other funding company?",
        "My client already has funding from a competitor.",
    ),
}

PLAYBOOK_SECTIONS: Final[dict[str, dict[str, str]]] = {
    "Opening Framework": {
        "description": "How to open a conversation with a new attorney contact.",
        "prompt": (
            "Generate a comprehensive opening framework for initial attorney outreach in "
            "pre-settlement funding. Include: ideal opening lines, tone guidelines, key "
            "questions to ask, and how to establish credibility in the first 60 seconds."
        ),
    },
    "Value Proposition": {
        "description": "Core value messaging for pre-settlement funding.",
        "prompt": (
            "Create a clear, compelling value-proposition framework for pre-settlement "
            "funding when speaking with plaintiff attorneys. Include: the attorney's "
            "benefit (not just the plaintiff), differentiators, and how to frame the "
            "non-recourse nature as a benefit."
        ),
    },
    "Objection Handling Matrix": {
        "description": "Complete objection-response framework.",
        "prompt": (
            "Generate a comprehensive objection-handling matrix for pre-settlement funding "
            "sales. Cover the top 10 most common attorney objections, the psychology behind "
            "each, and a proven response framework. Format as a structured matrix."
        ),
    },
    "Case Type Positioning": {
        "description": "How to position funding for different case types.",
        "prompt": (
            "Create positioning frameworks for pre-settlement funding across these case "
            "types: Personal Injury, Medical Malpractice, Auto Accident, Workers "
            "Compensation, Wrongful Death. For each: typical attorney concern + ideal pitch."
        ),
    },
    "Closing Techniques": {
        "description": "Ethical closing strategies for attorney partnerships.",
        "prompt": (
            "Generate ethical, relationship-focused closing techniques for securing "
            "attorney referral partnerships in pre-settlement funding. Include: trial-close "
            "questions, partnership-proposal frameworks, long-term relationship positioning. "
            "Avoid pressure tactics."
        ),
    },
    "Follow-Up Cadence": {
        "description": "Optimal follow-up timing and messaging.",
        "prompt": (
            "Design an optimal follow-up cadence for attorney outreach in pre-settlement "
            "funding. Include timing, channel (phone/email/LinkedIn), messaging templates "
            "for each touch, and when to stop. Cover both warm and cold leads."
        ),
    },
}

ONBOARDING_PHASES: Final[tuple[str, ...]] = (
    "Week 1: Industry & Product Knowledge",
    "Week 2: Sales Process & CRM",
    "Week 3: Shadowing & First Calls",
    "Week 4: Independent Outreach",
    "30-60-90 Day Full Plan",
)


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────
def _stable_key(prefix: str, *parts: str) -> str:
    """Deterministic widget key (replaces unsafe `hash()`)."""
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _init_state() -> None:
    st.session_state.setdefault("roleplay_history", [])
    st.session_state.setdefault("roleplay_active", False)
    st.session_state.setdefault("selected_objection", "")


def _ai_safe(system: str, prompt: str, *, label: str) -> str | None:
    try:
        with st.spinner(f"Generating {label}..."):
            return generate_response(system, prompt)
    except Exception:
        log.exception("AI call failed: %s", label)
        st.error(f"Failed to generate {label}. Please try again.")
        return None


# ─────────────────────────────────────────────────────────────
# TABS
# ─────────────────────────────────────────────────────────────
def _tab_objection() -> None:
    st.subheader("AI Objection Handler")
    st.markdown(
        "Type an attorney objection below, and the AI will generate a customized "
        "response using the CEO's proven methodology — specific to pre-settlement legal funding."
    )

    col_input, col_config = st.columns([3, 1])

    with col_config:
        case_type = st.selectbox("Case Type Context", CASE_TYPES, index=0, key="obj_case")
        st.markdown("---")
        st.markdown("##### Quick Objections")
        for category, objections in COMMON_OBJECTIONS.items():
            with st.expander(f"📁 {category}"):
                for obj in objections:
                    if st.button(
                        obj,
                        key=_stable_key("obj", category, obj),
                        use_container_width=True,
                    ):
                        st.session_state["selected_objection"] = obj

    with col_input:
        default_text = st.session_state.get("selected_objection", "")
        objection = st.text_area(
            "Attorney's Objection",
            value=default_text,
            height=100,
            max_chars=_MAX_INPUT_CHARS,
            placeholder="e.g., 'Your rates are too high — I can't in good conscience refer my clients to you.'",
            key="obj_textarea",
        )

        if st.button("🤖 Generate Response", type="primary",
                     use_container_width=True, key="btn_obj_gen"):
            text = objection.strip()
            if not text:
                st.warning("Please enter an objection to analyze.")
                return

            try:
                with st.spinner("AI analyzing objection and generating response..."):
                    response = generate_sales_response(text, case_type)
            except Exception:
                log.exception("Sales response generation failed")
                st.error("Failed to generate response. Check logs / API key.")
                return

            st.markdown("---")
            st.markdown("### 🎯 AI Response")
            st.markdown(response)

            # Clear the quick-pick cache on next run (avoids stale prefill).
            st.session_state["selected_objection"] = ""


def _tab_roleplay() -> None:
    st.subheader("🎭 AI Role-Play Coach")
    st.markdown(
        "Practice real sales conversations. The AI plays the role of a skeptical attorney, "
        "and then scores your response."
    )

    col_setup, col_conv = st.columns([1, 2])

    with col_setup:
        st.markdown("##### Scenario Setup")
        rp_case = st.selectbox("Case Type", CASE_TYPES, key="rp_case")
        rp_difficulty: Difficulty = st.select_slider(
            "Difficulty",
            options=("Friendly", "Neutral", "Skeptical", "Hostile"),
            value="Skeptical", key="rp_diff",
        )
        rp_scenario = st.selectbox("Scenario", (
            "Cold Outreach — First Contact",
            "Conference Follow-Up — Warm Lead",
            "Existing Relationship — Rate Negotiation",
            "Referral Introduction — New Attorney",
            "Win-Back — Lost Relationship",
        ), key="rp_scenario")

        if st.button("🎬 Start New Scenario", type="primary",
                     use_container_width=True, key="btn_rp_start"):
            st.session_state["roleplay_history"] = []
            st.session_state["roleplay_active"] = True

            sys_prompt = (
                f"You are role-playing as a {rp_difficulty.lower()} plaintiff attorney "
                f"in a {rp_case} practice. Scenario: {rp_scenario}. "
                "Stay in character. Be realistic. Challenge the sales rep appropriately "
                "for your difficulty level. Keep responses to 2-4 sentences. "
                "End with a question or challenge."
            )
            opening = _ai_safe(
                sys_prompt,
                "Start the conversation. You are the attorney — deliver your opening line.",
                label="opening",
            )
            if opening:
                st.session_state["roleplay_history"].append(("Attorney", opening))

        if st.session_state["roleplay_active"]:
            if st.button("📊 End & Score Me",
                         use_container_width=True, key="btn_rp_end"):
                st.session_state["roleplay_active"] = False

        if st.session_state["roleplay_history"]:
            if st.button("🧹 Reset Conversation",
                         use_container_width=True, key="btn_rp_reset"):
                st.session_state["roleplay_history"] = []
                st.session_state["roleplay_active"] = False
                st.rerun()

    with col_conv:
        history: list[tuple[Role, str]] = st.session_state["roleplay_history"]
        if not history:
            st.info("Configure a scenario on the left and click **Start New Scenario**.")
            return

        st.markdown("##### Conversation")
        for role, msg in history:
            avatar = "⚖️" if role == "Attorney" else "💼"
            st.chat_message("user" if role == "Attorney" else "assistant",
                            avatar=avatar).markdown(msg)

        if st.session_state["roleplay_active"]:
            if len(history) >= _MAX_HISTORY:
                st.warning(f"Conversation length capped at {_MAX_HISTORY} turns. End & score the session.")
                return

            rep_response = st.text_area(
                "Your Response:", key="rp_input", height=80,
                max_chars=_MAX_INPUT_CHARS,
            )
            if st.button("Send", key="rp_send"):
                text = rep_response.strip()
                if not text:
                    st.warning("Please type a response before sending.")
                    return
                history.append(("You", text))

                history_text = "\n".join(f"{r}: {m}" for r, m in history)
                attorney_reply = _ai_safe(
                    (f"You are a {rp_difficulty.lower()} attorney in a {rp_case} practice. "
                     f"Scenario: {rp_scenario}. Stay in character. 2-4 sentences."),
                    f"Conversation so far:\n{history_text}\n\nRespond as the attorney:",
                    label="attorney reply",
                )
                if attorney_reply:
                    history.append(("Attorney", attorney_reply))
                st.rerun()

        # Scoring
        if not st.session_state["roleplay_active"] and len(history) > 1:
            st.markdown("---")
            st.markdown("### 📊 Performance Score")
            history_text = "\n".join(f"{r}: {m}" for r, m in history)
            score = _ai_safe(
                "You are a sales coach evaluating a rep's conversation with an "
                "attorney about pre-settlement funding.",
                (f"Score this conversation on a scale of 1-10 for each category:\n\n"
                 f"Conversation:\n{history_text}\n\n"
                 "Score:\n"
                 "1. **Rapport Building** (1-10)\n"
                 "2. **Objection Handling** (1-10)\n"
                 "3. **Value Communication** (1-10)\n"
                 "4. **Professional Tone** (1-10)\n"
                 "5. **Call to Action / Next Steps** (1-10)\n"
                 "6. **Overall Score** (1-10)\n\n"
                 "Then provide 2-3 specific improvement tips."),
                label="performance score",
            )
            if score:
                st.markdown(score)


def _tab_playbook() -> None:
    st.subheader("📖 CEO Sales Methodology — Codified")
    st.markdown(
        "The full sales playbook, structured from the CEO's methodology. "
        "Each section can be regenerated or customized by the AI."
    )

    for section_name, data in PLAYBOOK_SECTIONS.items():
        with st.expander(f"📘 {section_name}", expanded=False):
            st.markdown(f"*{data['description']}*")
            if st.button(f"🤖 Generate {section_name}",
                         key=_stable_key("pb", section_name)):
                content = _ai_safe(
                    "You are the sales-methodology architect for a pre-settlement "
                    "legal funding company. Generate detailed, actionable sales "
                    "playbook content.",
                    data["prompt"],
                    label=section_name,
                )
                if content:
                    st.markdown(content)


def _tab_onboarding() -> None:
    st.subheader("🎓 New Rep Onboarding System")
    st.markdown("AI-generated onboarding materials for ramping new sales reps in pre-settlement funding.")

    phase = st.selectbox("Select Onboarding Phase", ONBOARDING_PHASES, key="onb_phase")

    if st.button("📋 Generate Onboarding Plan", type="primary", key="btn_onb_gen"):
        plan = _ai_safe(
            "You are the Sales Training Director for a pre-settlement legal "
            "funding company.",
            (f"Generate a comprehensive onboarding plan for: {phase}\n\n"
             "For a new sales rep at a pre-settlement funding company, include:\n"
             "1. **Learning Objectives** for the period\n"
             "2. **Daily Schedule / Activities**\n"
             "3. **Key Knowledge Areas** to master\n"
             "4. **Practice Exercises** (with specific scenarios)\n"
             "5. **Assessment Criteria** — how to measure readiness\n"
             "6. **Resources Needed**\n"
             "7. **Common New Rep Mistakes** to avoid in this phase"),
            label="onboarding plan",
        )
        if plan:
            st.markdown(plan)


def render() -> None:
    """Streamlit entry point — Module 1."""
    try:
        st.title("🎯 AI Sales Playbook Engine")
        st.caption(
            "The 'CEO Doppelgänger' — AI-powered objection handling, coaching, "
            "and sales methodology codification."
        )
        _init_state()

        t1, t2, t3, t4 = st.tabs([
            "💬 Objection Handler",
            "🎭 Role-Play Simulator",
            "📖 Sales Playbook",
            "🎓 Rep Onboarding",
        ])
        with t1: _tab_objection()
        with t2: _tab_roleplay()
        with t3: _tab_playbook()
        with t4: _tab_onboarding()
    except Exception as exc:
        st.error("❌ Sales Playbook temporarily unavailable.")
        st.info("Please try again or contact support if the issue persists.")


__all__ = ["render"]