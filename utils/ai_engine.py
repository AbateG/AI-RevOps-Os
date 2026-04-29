"""
AI Engine — Groq API wrapper for AI-RevOps-OS.

Features:
    - Lazy, cached client initialization.
    - Automatic retries with exponential backoff (429, 5xx, network errors).
    - Fallback to a smaller model on persistent overload.
    - Hard timeouts to prevent UI hangs.
    - Structured "demo-mode" fallback when API key is absent.
    - Type-safe public API; raises typed exceptions on hard failure.
"""
from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time
from functools import lru_cache
from typing import Any, Callable, Final

from config.settings import (
    AI_ENABLED,
    GROQ_API_KEY,
    GROQ_FALLBACK_MODEL,
    GROQ_MAX_RETRIES,
    GROQ_MAX_TOKENS,
    GROQ_MODEL,
    GROQ_TEMPERATURE,
    GROQ_TIMEOUT_SECONDS,
)

log = logging.getLogger(__name__)

# Groq SDK is optional; if missing or no API key, we run in demo mode.
try:
    from groq import Groq  # type: ignore
    _GROQ_AVAILABLE: Final[bool] = True
except ImportError:  # pragma: no cover
    Groq = None  # type: ignore[assignment]
    _GROQ_AVAILABLE = False
    log.info("groq package not installed — AI engine running in demo mode.")

# Conservative ceilings (Llama-3.3 context = 128k, but inputs > ~8k get expensive/slow).
_MAX_PROMPT_CHARS: Final[int] = 32_000
_MAX_SYSTEM_CHARS: Final[int] = 8_000

# Retry tuning.
_BACKOFF_BASE_SECONDS: Final[float] = 1.0
_BACKOFF_CAP_SECONDS: Final[float] = 16.0


# ─────────────────────────────────────────────────────────────
# EXCEPTIONS
# ─────────────────────────────────────────────────────────────
class AIEngineError(RuntimeError):
    """Base exception raised by the AI engine on unrecoverable errors."""


class AIEngineRateLimited(AIEngineError):
    """Raised when the Groq free tier rate limit is hit even after retries."""


class AIEngineUnauthorized(AIEngineError):
    """Raised on HTTP 401 (invalid / missing API key)."""


class AIEngineUnavailable(AIEngineError):
    """Raised when the AI service is unreachable after retries."""


# ─────────────────────────────────────────────────────────────
# INPUT SANITIZATION
# ─────────────────────────────────────────────────────────────
def _sanitize_input(text: str) -> str:
    """Sanitize user input to prevent injection attacks."""
    if not isinstance(text, str):
        text = str(text)
    # Remove control characters except whitespace
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', text)
    return text.strip()


# ─────────────────────────────────────────────────────────────
# REQUEST DEDUPLICATION (prevent duplicate simultaneous requests)
# ─────────────────────────────────────────────────────────────
_request_cache: dict[str, dict[str, Any]] = {}
_request_lock = threading.Lock()
_DEDUP_WINDOW_SECONDS: Final[float] = 5.0  # 5-second dedup window

# ─────────────────────────────────────────────────────────────
# METRICS
# ─────────────────────────────────────────────────────────────
_metrics: dict[str, int] = {"requests": 0, "errors": 0, "tokens_est": 0}


def _make_request_key(system: str, user: str, **kwargs) -> str:
    """Generate a cache key for request deduplication."""
    # Hash system + user prompt to create a unique request signature
    sig = f"{system}||{user}||{sorted(kwargs.items())}"
    return hashlib.md5(sig.encode()).hexdigest()


def _get_cached_response(key: str) -> str | None:
    """
    Retrieve cached response if still fresh (within DEDUP_WINDOW_SECONDS).
    If the request is still in-flight, wait up to 10 seconds for it to complete.
    """
    with _request_lock:
        if key not in _request_cache:
            return None

        cache_entry = _request_cache[key]
        elapsed = time.time() - cache_entry["created_at"]

        # Request still in-flight
        if cache_entry["result"] is None:
            in_flight_for = elapsed
            if in_flight_for < 30.0:  # Max 30 seconds to wait
                log.debug(
                    "Request dedup: waiting for in-flight request "
                    "(%.1fs elapsed)", in_flight_for
                )
                # Release lock and wait
                return "IN_FLIGHT"
            else:
                # Request has been in-flight too long; treat as failed
                log.warning(
                    "Request dedup: request in-flight for %.1fs, "
                    "allowing new attempt", in_flight_for
                )
                return None

        # Request completed; check freshness
        if elapsed < _DEDUP_WINDOW_SECONDS:
            log.debug(
                "Request dedup: returning cached response "
                "(%.1fs fresh)", elapsed
            )
            return cache_entry["result"]

        # Cache expired
        return None


def _wait_for_in_flight(key: str, timeout_sec: float = 10.0) -> str | None:
    """Wait for an in-flight request to complete."""
    deadline = time.time() + timeout_sec
    check_interval = 0.1

    while time.time() < deadline:
        with _request_lock:
            if key in _request_cache and _request_cache[key]["result"] is not None:
                return _request_cache[key]["result"]
        time.sleep(check_interval)

    log.warning("Request dedup: timeout waiting for in-flight request after %.1fs", timeout_sec)
    return None


def _set_result(key: str, result: str) -> None:
    """Mark request as completed with a result."""
    with _request_lock:
        if key in _request_cache:
            _request_cache[key]["result"] = result


def _mark_in_flight(key: str) -> None:
    """Mark a request as in-flight."""
    with _request_lock:
        _request_cache[key] = {
            "created_at": time.time(),
            "result": None,
        }


# ─────────────────────────────────────────────────────────────
# CLIENT
# ─────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _client() -> Any | None:
    """Return a memoized Groq client, or None if unavailable."""
    if not _GROQ_AVAILABLE or not AI_ENABLED:
        return None
    try:
        return Groq(api_key=GROQ_API_KEY, timeout=GROQ_TIMEOUT_SECONDS)
    except Exception:  # pragma: no cover
        log.exception("Failed to initialize Groq client")
        return None


def is_available() -> bool:
    """True iff a real Groq client could be instantiated."""
    return _client() is not None


def get_metrics() -> dict[str, int]:
    """Return AI engine usage metrics."""
    return _metrics.copy()


# ─────────────────────────────────────────────────────────────
# INTERNAL: SAFE PROMPT TRUNCATION
# ─────────────────────────────────────────────────────────────
def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    log.warning("Truncating prompt from %d to %d chars", len(text), limit)
    return text[:limit] + "\n\n[…truncated for context window…]"


def _classify_http_error(err: Exception) -> str:
    """Heuristic classification when the SDK raises a generic exception."""
    msg = str(err).lower()
    if "429" in msg or "rate" in msg or "quota" in msg:
        return "rate_limit"
    if "401" in msg or "unauthorized" in msg or "invalid api key" in msg:
        return "unauthorized"
    if any(c in msg for c in ("500", "502", "503", "504", "timeout", "connection")):
        return "transient"
    return "unknown"


# ─────────────────────────────────────────────────────────────
# CORE
# ─────────────────────────────────────────────────────────────
def generate_response(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    json_mode: bool = False,
    model: str | None = None,
) -> str:
    """
    Generate a chat completion.

    Returns a string on success (real AI or demo-mode fallback).
    Raises an `AIEngineError` subclass on hard, unrecoverable failure.

    Implements request deduplication: identical requests within 5 seconds
    will return the cached response instead of making a new API call.
    """
    # Use `is None` so explicit 0/0.0 isn't accidentally swapped out.
    temp = GROQ_TEMPERATURE if temperature is None else float(temperature)
    tokens = GROQ_MAX_TOKENS if max_tokens is None else int(max_tokens)

    sys_prompt = _truncate(_sanitize_input(str(system_prompt or "")), _MAX_SYSTEM_CHARS)
    usr_prompt = _truncate(_sanitize_input(str(user_prompt   or "")), _MAX_PROMPT_CHARS)

    # Check for cached/deduped request
    cache_key = _make_request_key(
        sys_prompt, usr_prompt,
        temperature=temp, max_tokens=tokens,
        json_mode=json_mode, model=model
    )

    cached = _get_cached_response(cache_key)
    if cached == "IN_FLIGHT":
        log.info("Waiting for in-flight duplicate request...")
        result = _wait_for_in_flight(cache_key)
        if result:
            return result
        # Timed out waiting; fall through to make new request
    elif cached is not None:
        return cached

    # Mark request as in-flight
    _mark_in_flight(cache_key)

    try:
        client = _client()
        if client is None:
            result = _demo_fallback(sys_prompt, usr_prompt)
            _set_result(cache_key, result)
            _metrics["requests"] += 1
            _metrics["tokens_est"] += len(result) // 4
            return result

        primary_model = model or GROQ_MODEL
        last_error: Exception | None = None

        for attempt in range(1, GROQ_MAX_RETRIES + 1):
            # Use the fallback model after the second failed attempt.
            active_model = primary_model if attempt < 3 else GROQ_FALLBACK_MODEL
            try:
                kwargs: dict[str, Any] = {
                    "model": active_model,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user",   "content": usr_prompt},
                    ],
                    "temperature": max(0.0, min(2.0, temp)),
                    "max_tokens": max(1, min(8192, tokens)),
                }
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}

                log.debug("Groq request (attempt %d, model=%s)", attempt, active_model)
                resp = client.chat.completions.create(**kwargs)
                content = resp.choices[0].message.content if resp.choices else ""
                result = (content or "").strip() or _demo_fallback(sys_prompt, usr_prompt)
                _set_result(cache_key, result)
                _metrics["requests"] += 1
                _metrics["tokens_est"] += len(result) // 4
                return result

            except Exception as exc:  # broad — Groq SDK doesn't expose typed errors uniformly
                last_error = exc
                kind = _classify_http_error(exc)
                log.warning("Groq error (attempt %d/%d, %s): %s",
                            attempt, GROQ_MAX_RETRIES, kind, exc)

                if kind == "unauthorized":
                    raise AIEngineUnauthorized(
                        "Invalid GROQ_API_KEY. Set a valid key and restart."
                    ) from exc

                if kind in ("rate_limit", "transient", "unknown") and attempt < GROQ_MAX_RETRIES:
                    # Exponential backoff with full jitter.
                    delay = min(
                        _BACKOFF_CAP_SECONDS,
                        _BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)),
                    )
                    time.sleep(random.uniform(0, delay))
                    continue

                # Out of retries.
                if kind == "rate_limit":
                    raise AIEngineRateLimited(
                        "Groq free-tier rate limit reached. Please wait a moment."
                    ) from exc
                raise AIEngineUnavailable(
                    f"AI service unavailable after {GROQ_MAX_RETRIES} attempts."
                ) from exc

        # Should not reach here; defensive.
        raise AIEngineUnavailable(str(last_error) if last_error else "Unknown error")

    except Exception as e:
        # On error, don't cache the failure
        with _request_lock:
            if cache_key in _request_cache:
                del _request_cache[cache_key]
        raise


# ─────────────────────────────────────────────────────────────
# DEMO FALLBACK
# ─────────────────────────────────────────────────────────────
def _demo_fallback(system_prompt: str, user_prompt: str) -> str:
    sys_excerpt = (system_prompt[:100] + "…") if len(system_prompt) > 100 else system_prompt
    usr_excerpt = (user_prompt[:200]   + "…") if len(user_prompt)   > 200 else user_prompt
    return (
        "**🤖 AI Engine — Demo Mode**\n\n"
        "_Live AI is offline because no `GROQ_API_KEY` is configured._\n\n"
        "**To enable live responses:**\n"
        "1. Sign up free at [console.groq.com](https://console.groq.com)\n"
        "2. Generate an API key\n"
        "3. Export it: `export GROQ_API_KEY='gsk_…'`\n\n"
        "---\n\n"
        f"**System Context Preview:** {sys_excerpt}\n\n"
        f"**Your Query Preview:** {usr_excerpt}\n\n"
        "**Sample Output Structure:**\n"
        "- Acknowledge the attorney's concern specifically\n"
        "- Reframe using value-based positioning\n"
        "- Provide a case study or data point\n"
        "- Offer a specific next step\n"
    )


# ─────────────────────────────────────────────────────────────
# PUBLIC HIGH-LEVEL HELPERS
# ─────────────────────────────────────────────────────────────
_SALES_SYSTEM = (
    "You are the AI Sales Coach for a pre-settlement legal funding company. "
    "You are trained on the CEO's proven sales methodology for building "
    "relationships with plaintiff attorneys.\n\n"
    "Key context:\n"
    "- Pre-settlement funding provides non-recourse cash advances to plaintiffs "
    "awaiting lawsuit settlements.\n"
    "- Your primary customers are plaintiff attorneys (PI, medical malpractice, etc.).\n"
    "- Attorneys refer their clients (plaintiffs) to the funding company.\n"
    "- The company advances 10-20% of the estimated settlement value.\n"
    "- It is NOT a loan — plaintiffs only repay if they win their case.\n"
    "- Relationships with attorneys are built through conferences, LinkedIn, and direct outreach.\n\n"
    "Your responses must be:\n"
    "1. Empathetic and relationship-focused (attorneys are partners, not targets).\n"
    "2. Specific to the pre-settlement funding industry.\n"
    "3. Actionable with exact language the rep can use.\n"
    "4. Compliant and ethical (no pressure tactics)."
)


def generate_sales_response(objection: str, case_type: str = "Personal Injury") -> str:
    """Generate an objection-handling script for sales reps."""
    user_prompt = (
        f"An attorney has raised this objection during a sales conversation about "
        f"referring their {case_type} clients for pre-settlement funding:\n\n"
        f'OBJECTION: "{objection}"\n\n'
        "Provide:\n"
        "1. **Why They're Saying This** — the underlying concern (2-3 sentences)\n"
        "2. **The Reframe** — how to shift the conversation (2-3 sentences)\n"
        "3. **Exact Script** — word-for-word response (4-6 sentences)\n"
        "4. **Follow-Up Question** — one question to keep the conversation going\n"
        "5. **Supporting Data Point** — one statistic or case study to reinforce value"
    )
    return generate_response(_SALES_SYSTEM, user_prompt)


def generate_followup_sequence(
    attorney_name: str,
    conference: str,
    practice_area: str,
    interest_level: str,
) -> str:
    """Generate a personalized post-conference follow-up sequence."""
    system_prompt = (
        "You are the AI Marketing Engine for a pre-settlement legal funding company. "
        "Generate professional, personalized follow-up sequences for attorneys met "
        "at legal conferences.\n"
        "Tone: Warm, professional, value-driven. Never salesy or pushy.\n"
        "Goal: Build a long-term referral relationship, not close a one-time deal."
    )
    user_prompt = (
        "Generate a 3-touch follow-up sequence for:\n"
        f"- Attorney: {attorney_name}\n"
        f"- Met at: {conference}\n"
        f"- Practice Area: {practice_area}\n"
        f"- Interest Level: {interest_level}\n\n"
        "For each touch, provide:\n"
        "1. **Channel** (Email or LinkedIn)\n"
        "2. **Timing** (days after conference)\n"
        "3. **Subject Line** (if email)\n"
        "4. **Message** (3-5 sentences, personalized)\n"
        "5. **Call to Action** (specific next step)"
    )
    return generate_response(system_prompt, user_prompt)


def generate_sop(workflow_name: str, steps_description: str) -> str:
    """Generate a Standard Operating Procedure document."""
    system_prompt = (
        "You are an operations-systems architect for a pre-settlement legal funding "
        "company. Generate comprehensive, clear SOPs that any team member can follow. "
        "Format: Professional, numbered steps with responsible parties and quality "
        "checks. Include: Purpose, scope, prerequisites, step-by-step process, quality "
        "checkpoints, and escalation paths."
    )
    user_prompt = (
        f"Generate a complete SOP for the following workflow:\n\n"
        f"WORKFLOW: {workflow_name}\n"
        f"DESCRIPTION:\n{steps_description}\n\n"
        "Structure the SOP with:\n"
        "1. **Purpose and Scope**\n"
        "2. **Prerequisites**\n"
        "3. **Step-by-Step Process** (numbered, with responsible party for each step)\n"
        "4. **Quality Checkpoints**\n"
        "5. **Escalation Paths**\n"
        "6. **KPIs to Track**\n"
        "7. **Revision History placeholder**"
    )
    return generate_response(system_prompt, user_prompt, temperature=0.4)


def generate_ceo_briefing(data_summary: str) -> str:
    """Generate a weekly CEO briefing from operational data."""
    system_prompt = (
        "You are the AI Executive Assistant for the CEO of a pre-settlement legal "
        "funding company. Generate concise, decision-ready weekly briefings. "
        "Focus on: What needs attention NOW, what's working, what's at risk, and "
        "recommended actions. Be direct and data-driven. The CEO has limited time."
    )
    user_prompt = (
        f"Based on the following weekly data, generate a CEO briefing:\n\n"
        f"{data_summary}\n\n"
        "Structure:\n"
        "1. **Needs Immediate Attention** (2-3 critical items)\n"
        "2. **What's Working** (2-3 wins)\n"
        "3. **Watch List** (2-3 emerging risks)\n"
        "4. **Key Numbers This Week** (5-6 metrics with trend arrows)\n"
        "5. **Recommended Actions** (3-4 specific next steps)\n"
        "6. **This Week's Priorities** (top 3)"
    )
    return generate_response(system_prompt, user_prompt, temperature=0.4)


__all__ = [
    "AIEngineError", "AIEngineRateLimited", "AIEngineUnauthorized",
    "AIEngineUnavailable",
    "is_available", "generate_response", "get_metrics",
    "generate_sales_response", "generate_followup_sequence",
    "generate_sop", "generate_ceo_briefing",
]