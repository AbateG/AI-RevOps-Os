"""
AI-RevOps-OS — Synthetic Data Generator

Generates a deterministic, realistic Pre-Settlement Funding dataset.
Zero PII — all entities are fictional (Faker-generated).

Usage:
    python -m data.generate_synthetic_data                 # default
    python -m data.generate_synthetic_data --reset --seed 7
    python -m data.generate_synthetic_data --attorneys 1000 --cases 2500
"""
from __future__ import annotations

import argparse
import logging
import random
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterator

# Allow running as a script from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from faker import Faker  # noqa: E402

from config.settings import (  # noqa: E402
    CASE_TYPES, CONFERENCE_NAMES, DB_PATH, KPI_TARGETS,
    PIPELINE_STAGES, RANDOM_SEED, SALES_REPS, configure_logging,
)

log = logging.getLogger("revops.datagen")

# ─────────────────────────────────────────────────────────────
# DATABASE SCHEMA  (with indices + foreign keys)
# ─────────────────────────────────────────────────────────────
SCHEMA: str = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS attorneys (
    attorney_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name               TEXT NOT NULL,
    last_name                TEXT NOT NULL,
    firm_name                TEXT NOT NULL,
    email                    TEXT,
    phone                    TEXT,
    practice_area            TEXT,
    state                    TEXT,
    city                     TEXT,
    lead_tier                TEXT,
    lead_source              TEXT,
    linkedin_url             TEXT,
    lifetime_cases_referred  INTEGER NOT NULL DEFAULT 0 CHECK (lifetime_cases_referred >= 0),
    lifetime_revenue         REAL    NOT NULL DEFAULT 0.0 CHECK (lifetime_revenue >= 0),
    relationship_score       REAL    NOT NULL DEFAULT 0.0 CHECK (relationship_score BETWEEN 0 AND 100),
    created_at               TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_contact_date        TIMESTAMP,
    assigned_rep             TEXT
);
CREATE INDEX IF NOT EXISTS idx_attorneys_tier  ON attorneys(lead_tier);
CREATE INDEX IF NOT EXISTS idx_attorneys_state ON attorneys(state);
CREATE INDEX IF NOT EXISTS idx_attorneys_rep   ON attorneys(assigned_rep);

CREATE TABLE IF NOT EXISTS cases (
    case_id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    attorney_id              INTEGER NOT NULL REFERENCES attorneys(attorney_id) ON DELETE CASCADE,
    plaintiff_name           TEXT NOT NULL,
    case_type                TEXT NOT NULL,
    case_description         TEXT,
    pipeline_stage           TEXT NOT NULL,
    estimated_settlement     REAL CHECK (estimated_settlement >= 0),
    funding_amount_requested REAL CHECK (funding_amount_requested >= 0),
    funding_amount_approved  REAL CHECK (funding_amount_approved  >= 0),
    interest_rate            REAL CHECK (interest_rate            >= 0),
    state_filed              TEXT,
    date_submitted           TIMESTAMP,
    date_reviewed            TIMESTAMP,
    date_funded              TIMESTAMP,
    date_repaid              TIMESTAMP,
    days_in_current_stage    INTEGER NOT NULL DEFAULT 0 CHECK (days_in_current_stage >= 0),
    assigned_rep             TEXT,
    is_stalled               INTEGER NOT NULL DEFAULT 0 CHECK (is_stalled IN (0, 1)),
    priority_flag            TEXT    NOT NULL DEFAULT 'Normal'
);
CREATE INDEX IF NOT EXISTS idx_cases_stage    ON cases(pipeline_stage);
CREATE INDEX IF NOT EXISTS idx_cases_funded   ON cases(date_funded);
CREATE INDEX IF NOT EXISTS idx_cases_stalled  ON cases(is_stalled);
CREATE INDEX IF NOT EXISTS idx_cases_attorney ON cases(attorney_id);

CREATE TABLE IF NOT EXISTS sales_activities (
    activity_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    rep_name             TEXT NOT NULL,
    activity_type        TEXT NOT NULL CHECK (activity_type IN ('Call','Email','Meeting','LinkedIn')),
    attorney_id          INTEGER REFERENCES attorneys(attorney_id) ON DELETE SET NULL,
    activity_date        DATE NOT NULL,
    duration_minutes     INTEGER CHECK (duration_minutes >= 0),
    outcome              TEXT,
    notes                TEXT,
    follow_up_required   INTEGER NOT NULL DEFAULT 0 CHECK (follow_up_required IN (0,1)),
    follow_up_date       DATE
);
CREATE INDEX IF NOT EXISTS idx_activities_date ON sales_activities(activity_date);
CREATE INDEX IF NOT EXISTS idx_activities_rep  ON sales_activities(rep_name);

CREATE TABLE IF NOT EXISTS conferences (
    conference_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    conference_name        TEXT NOT NULL,
    location               TEXT,
    start_date             DATE,
    end_date               DATE,
    total_leads_captured   INTEGER NOT NULL DEFAULT 0,
    total_meetings_booked  INTEGER NOT NULL DEFAULT 0,
    total_cost             REAL    NOT NULL DEFAULT 0.0,
    revenue_attributed     REAL    NOT NULL DEFAULT 0.0,
    roi                    REAL    NOT NULL DEFAULT 0.0,
    status                 TEXT    NOT NULL DEFAULT 'Upcoming'
                                  CHECK (status IN ('Upcoming','In Progress','Completed'))
);

CREATE TABLE IF NOT EXISTS conference_leads (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    conference_id       INTEGER NOT NULL REFERENCES conferences(conference_id) ON DELETE CASCADE,
    attorney_id         INTEGER NOT NULL REFERENCES attorneys(attorney_id)     ON DELETE CASCADE,
    conversation_notes  TEXT,
    interest_level      TEXT CHECK (interest_level IN ('Hot','Warm','Cold')),
    follow_up_status    TEXT NOT NULL DEFAULT 'Pending'
                              CHECK (follow_up_status IN ('Pending','Contacted','Meeting Set','Converted')),
    follow_up_date      DATE,
    days_since_event    INTEGER NOT NULL DEFAULT 0 CHECK (days_since_event >= 0)
);
CREATE INDEX IF NOT EXISTS idx_conf_leads_status ON conference_leads(follow_up_status);

CREATE TABLE IF NOT EXISTS rep_performance (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    rep_name              TEXT NOT NULL,
    performance_date      DATE NOT NULL,
    calls_made            INTEGER NOT NULL DEFAULT 0,
    emails_sent           INTEGER NOT NULL DEFAULT 0,
    meetings_held         INTEGER NOT NULL DEFAULT 0,
    linkedin_messages     INTEGER NOT NULL DEFAULT 0,
    new_leads_generated   INTEGER NOT NULL DEFAULT 0,
    pipeline_value_added  REAL    NOT NULL DEFAULT 0.0,
    deals_closed          INTEGER NOT NULL DEFAULT 0,
    revenue_closed        REAL    NOT NULL DEFAULT 0.0,
    kpi_score             REAL    NOT NULL DEFAULT 0.0 CHECK (kpi_score BETWEEN 0 AND 100),
    UNIQUE(rep_name, performance_date)
);
CREATE INDEX IF NOT EXISTS idx_perf_date ON rep_performance(performance_date);
CREATE INDEX IF NOT EXISTS idx_perf_rep  ON rep_performance(rep_name);

CREATE TABLE IF NOT EXISTS ceo_tasks (
    task_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_type        TEXT NOT NULL,
    description      TEXT,
    priority         TEXT NOT NULL DEFAULT 'Medium'
                          CHECK (priority IN ('Critical','High','Medium','Low')),
    status           TEXT NOT NULL DEFAULT 'Pending'
                          CHECK (status   IN ('Pending','In Progress','Delegated','Completed')),
    delegated_to     TEXT,
    estimated_hours  REAL NOT NULL DEFAULT 1.0 CHECK (estimated_hours >= 0),
    actual_hours     REAL CHECK (actual_hours >= 0),
    created_date     DATE,
    due_date         DATE,
    completed_date   DATE,
    ai_automatable   INTEGER NOT NULL DEFAULT 0 CHECK (ai_automatable IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_ceo_tasks_status ON ceo_tasks(status);

CREATE TABLE IF NOT EXISTS sops (
    sop_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    department    TEXT,
    workflow_area TEXT,
    version       TEXT NOT NULL DEFAULT '1.0',
    status        TEXT NOT NULL DEFAULT 'Draft'
                       CHECK (status IN ('Draft','Review','Approved','Active')),
    content       TEXT,
    created_date  DATE,
    last_updated  DATE,
    owner         TEXT
);

CREATE TABLE IF NOT EXISTS linkedin_activities (
    id                            INTEGER PRIMARY KEY AUTOINCREMENT,
    post_date                     DATE,
    post_type                     TEXT,
    content_preview               TEXT,
    impressions                   INTEGER NOT NULL DEFAULT 0,
    engagements                   INTEGER NOT NULL DEFAULT 0,
    profile_views                 INTEGER NOT NULL DEFAULT 0,
    connection_requests_sent      INTEGER NOT NULL DEFAULT 0,
    connection_requests_accepted  INTEGER NOT NULL DEFAULT 0,
    messages_sent                 INTEGER NOT NULL DEFAULT 0,
    replies_received              INTEGER NOT NULL DEFAULT 0
);
"""

US_STATES = (
    "CA","TX","FL","NY","IL","PA","OH","GA","NC","MI",
    "NJ","VA","WA","AZ","MA","TN","IN","MO","MD","CO",
)

LAW_FIRM_SUFFIXES = (
    "& Associates", "Law Group", "Legal", "Law Firm", "& Partners",
    "Legal Services", "Trial Attorneys", "Injury Law", "Law Offices", "Legal Group",
)

LEAD_SOURCES = (
    "Conference", "LinkedIn", "Referral", "Cold Outreach",
    "Website Inquiry", "Industry Event", "Partner Referral",
)


@contextmanager
def db_connection(path: Path) -> Iterator[sqlite3.Connection]:
    """Context-managed SQLite connection with FK + WAL + busy-timeout."""
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        yield conn
    finally:
        conn.close()


def create_database(conn: sqlite3.Connection) -> None:
    with conn:
        conn.executescript(SCHEMA)
    log.info("Database schema initialized at %s", DB_PATH)


def _safe_email_local(s: str) -> str:
    """Sanitize a name fragment for the local part of an email."""
    return "".join(c for c in s.lower() if c.isalnum() or c in "._-") or "user"


# ─────────────────────────────────────────────────────────────
# GENERATORS
# ─────────────────────────────────────────────────────────────
def generate_attorneys(conn: sqlite3.Connection, fake: Faker, rng: random.Random, n: int) -> None:
    tiers = ("Tier 1 - High Value", "Tier 2 - Growth", "Tier 3 - Nurture", "Tier 4 - New")
    weights = (0.10, 0.20, 0.35, 0.35)
    rep_names = [r.name for r in SALES_REPS]

    rows = []
    for _ in range(n):
        first, last = fake.first_name(), fake.last_name()
        tier = rng.choices(tiers, weights=weights, k=1)[0]

        if tier.startswith("Tier 1"):
            cases = rng.randint(15, 80); revenue = cases * rng.uniform(12_000, 25_000); rel = rng.uniform(75, 100)
        elif tier.startswith("Tier 2"):
            cases = rng.randint(5, 20);  revenue = cases * rng.uniform(8_000, 18_000);  rel = rng.uniform(50, 80)
        elif tier.startswith("Tier 3"):
            cases = rng.randint(1, 8);   revenue = cases * rng.uniform(5_000, 15_000);  rel = rng.uniform(25, 55)
        else:
            cases = rng.randint(0, 2);   revenue = cases * rng.uniform(3_000, 10_000);  rel = rng.uniform(0, 30)

        created      = fake.date_between(start_date="-3y", end_date="today")
        last_contact = fake.date_between(start_date=created, end_date="today")

        rows.append((
            first, last,
            f"{last} {rng.choice(LAW_FIRM_SUFFIXES)}",
            f"{_safe_email_local(first)}.{_safe_email_local(last)}@{fake.domain_name()}",
            fake.phone_number(),
            rng.choice(CASE_TYPES),
            rng.choice(US_STATES),
            fake.city(),
            tier,
            rng.choice(LEAD_SOURCES),
            f"https://linkedin.com/in/{_safe_email_local(first)}-{_safe_email_local(last)}-{rng.randint(1000, 9999)}",
            cases, round(revenue, 2), round(rel, 1),
            created.isoformat(), last_contact.isoformat(),
            rng.choice(rep_names),
        ))

    with conn:
        conn.executemany("""
            INSERT INTO attorneys (
                first_name, last_name, firm_name, email, phone,
                practice_area, state, city, lead_tier, lead_source,
                linkedin_url, lifetime_cases_referred, lifetime_revenue,
                relationship_score, created_at, last_contact_date, assigned_rep
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d attorneys", n)


def generate_cases(conn: sqlite3.Connection, fake: Faker, rng: random.Random, n: int) -> None:
    attorney_ids = [r[0] for r in conn.execute("SELECT attorney_id FROM attorneys")]
    if not attorney_ids:
        raise RuntimeError("Cannot generate cases — no attorneys exist")

    weights = (0.15, 0.12, 0.10, 0.13, 0.12, 0.10, 0.08, 0.12, 0.08)
    rep_names = [r.name for r in SALES_REPS]
    state_pool = ("CA","TX","FL","NY","IL","PA","OH","GA")

    rows = []
    for _ in range(n):
        stage = rng.choices(PIPELINE_STAGES, weights=weights, k=1)[0]
        idx = PIPELINE_STAGES.index(stage)

        case_type = rng.choice(CASE_TYPES)
        est_settlement = round(rng.uniform(25_000, 500_000), 2)
        funding_req    = round(est_settlement * rng.uniform(0.08, 0.20), 2)

        date_submitted = fake.date_between(start_date="-18m", end_date="today")
        date_reviewed = date_funded = date_repaid = None
        funding_approved = interest_rate = None

        if idx >= 5:
            date_reviewed = date_submitted + timedelta(days=rng.randint(1, 7))
        if idx >= 7:
            date_funded = date_submitted + timedelta(days=rng.randint(3, 21))
            funding_approved = round(funding_req * rng.uniform(0.6, 1.0), 2)
            interest_rate = round(rng.uniform(0.02, 0.04), 4)
        if idx >= 8 and date_funded is not None:
            date_repaid = date_funded + timedelta(days=rng.randint(90, 720))

        days_in_stage = rng.randint(0, 45)
        is_stalled = int(days_in_stage > 14 and idx < 7)
        if is_stalled and funding_req > 30_000:
            priority = "Critical"
        elif funding_req > 25_000:
            priority = "High"
        else:
            priority = "Normal"

        rows.append((
            rng.choice(attorney_ids), fake.name(), case_type,
            f"{case_type} case - {fake.sentence(nb_words=6)}",
            stage, est_settlement, funding_req, funding_approved, interest_rate,
            rng.choice(state_pool),
            date_submitted.isoformat(),
            date_reviewed.isoformat() if date_reviewed else None,
            date_funded.isoformat()   if date_funded   else None,
            date_repaid.isoformat()   if date_repaid   else None,
            days_in_stage, rng.choice(rep_names), is_stalled, priority,
        ))

    with conn:
        conn.executemany("""
            INSERT INTO cases (
                attorney_id, plaintiff_name, case_type, case_description,
                pipeline_stage, estimated_settlement, funding_amount_requested,
                funding_amount_approved, interest_rate, state_filed,
                date_submitted, date_reviewed, date_funded, date_repaid,
                days_in_current_stage, assigned_rep, is_stalled, priority_flag
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d cases", n)


def generate_sales_activities(conn: sqlite3.Connection, fake: Faker, rng: random.Random, days_back: int) -> None:
    attorney_ids = [r[0] for r in conn.execute("SELECT attorney_id FROM attorneys")]
    rep_lookup = {r.name: r for r in SALES_REPS}

    outcomes = {
        "Call":     ("Connected", "Voicemail", "No Answer", "Scheduled Meeting"),
        "Email":    ("Sent", "Replied", "Bounced"),
        "Meeting":  ("Completed", "No Show", "Rescheduled"),
        "LinkedIn": ("Connection Sent", "Message Sent", "Reply Received"),
    }

    rows = []
    today = date.today()
    for offset in range(days_back):
        day = today - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        for rep in rep_lookup.values():
            if "Senior" in rep.role:
                calls, emails = rng.randint(20, 35), rng.randint(30, 50)
            elif "Junior" in rep.role or "Business Development" in rep.role:
                calls, emails = rng.randint(10, 22), rng.randint(15, 35)
            else:
                calls, emails = rng.randint(15, 30), rng.randint(25, 45)

            for _ in range(calls):
                rows.append((
                    rep.name, "Call", rng.choice(attorney_ids), day.isoformat(),
                    rng.randint(2, 15), rng.choice(outcomes["Call"]),
                    None, rng.randint(0, 1),
                    (day + timedelta(days=rng.randint(1, 5))).isoformat(),
                ))
            for _ in range(emails):
                rows.append((
                    rep.name, "Email", rng.choice(attorney_ids), day.isoformat(),
                    rng.randint(1, 5), rng.choice(outcomes["Email"]),
                    None, 0, None,
                ))
            for _ in range(rng.randint(0, 3)):
                rows.append((
                    rep.name, "Meeting", rng.choice(attorney_ids), day.isoformat(),
                    rng.randint(15, 60), rng.choice(outcomes["Meeting"]),
                    fake.sentence(nb_words=8), 1,
                    (day + timedelta(days=rng.randint(1, 7))).isoformat(),
                ))

    with conn:
        conn.executemany("""
            INSERT INTO sales_activities (
                rep_name, activity_type, attorney_id, activity_date,
                duration_minutes, outcome, notes, follow_up_required, follow_up_date
            ) VALUES (?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d sales activities", len(rows))


def generate_conferences(conn: sqlite3.Connection, fake: Faker, rng: random.Random, n: int) -> None:
    attorney_ids = [r[0] for r in conn.execute("SELECT attorney_id FROM attorneys")]
    today = date.today()
    rows = []
    for _ in range(n):
        name = rng.choice(CONFERENCE_NAMES)
        start = fake.date_between(start_date="-12m", end_date="+3m")
        end   = start + timedelta(days=rng.randint(2, 4))
        status = "Completed" if end < today else ("In Progress" if start <= today else "Upcoming")
        leads = rng.randint(15, 80) if status == "Completed" else 0
        meetings = rng.randint(5, 20) if status == "Completed" else 0
        cost = round(rng.uniform(3_000, 25_000), 2)
        revenue = round(leads * rng.uniform(500, 3_000), 2) if status == "Completed" else 0.0
        roi = round(((revenue - cost) / cost) * 100, 1) if cost > 0 and status == "Completed" else 0.0

        rows.append((
            f"{name} {start.year}",
            f"{fake.city()}, {fake.state_abbr()}",
            start.isoformat(), end.isoformat(),
            leads, meetings, cost, revenue, roi, status,
        ))

    with conn:
        conn.executemany("""
            INSERT INTO conferences (
                conference_name, location, start_date, end_date,
                total_leads_captured, total_meetings_booked,
                total_cost, revenue_attributed, roi, status
            ) VALUES (?,?,?,?,?,?,?,?,?,?)
        """, rows)

    conf_ids = [r[0] for r in conn.execute(
        "SELECT conference_id FROM conferences WHERE status = 'Completed'"
    )]

    leads = []
    for cid in conf_ids:
        for _ in range(rng.randint(10, 50)):
            leads.append((
                cid, rng.choice(attorney_ids), fake.sentence(nb_words=10),
                rng.choices(("Hot","Warm","Cold"), weights=(0.2, 0.4, 0.4), k=1)[0],
                rng.choices(("Pending","Contacted","Meeting Set","Converted"),
                            weights=(0.15, 0.35, 0.25, 0.25), k=1)[0],
                (today + timedelta(days=rng.randint(-30, 14))).isoformat(),
                rng.randint(0, 60),
            ))
    with conn:
        conn.executemany("""
            INSERT INTO conference_leads (
                conference_id, attorney_id, conversation_notes,
                interest_level, follow_up_status, follow_up_date, days_since_event
            ) VALUES (?,?,?,?,?,?,?)
        """, leads)
    log.info("✅ Generated %d conferences with %d leads", n, len(leads))


def generate_rep_performance(conn: sqlite3.Connection, rng: random.Random, days_back: int) -> None:
    rep_lookup = {r.name: r for r in SALES_REPS}
    today = date.today()
    rows = []

    target_calls   = KPI_TARGETS["daily_calls_per_rep"]
    target_emails  = KPI_TARGETS["daily_emails_per_rep"]
    daily_meet_tgt = KPI_TARGETS["weekly_meetings_per_rep"] / 5

    for offset in range(days_back):
        day = today - timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        for rep in rep_lookup.values():
            if "Senior" in rep.role:
                mult = 1.3
            elif "Junior" in rep.role or "Business Development" in rep.role:
                mult = 0.7
            else:
                mult = 1.0

            calls    = max(0, int(rng.gauss(25, 5) * mult))
            emails   = max(0, int(rng.gauss(40, 8) * mult))
            meetings = max(0, int(rng.gauss(2, 1) * mult))
            li       = rng.randint(3, 15)
            new_leads = rng.randint(0, 4)
            pipe_val  = round(new_leads * rng.uniform(5_000, 30_000), 2)
            deals     = rng.choices((0, 1, 2), weights=(0.6, 0.3, 0.1), k=1)[0]
            revenue   = round(deals * rng.uniform(8_000, 25_000), 2)

            score = (
                min(calls    / target_calls,   1.0) * 25 +
                min(emails   / target_emails,  1.0) * 25 +
                min(meetings / daily_meet_tgt, 1.0) * 25 +
                min(deals,                     1.0) * 25
            )
            rows.append((
                rep.name, day.isoformat(), calls, emails, meetings, li,
                new_leads, pipe_val, deals, revenue, round(score, 1),
            ))

    with conn:
        conn.executemany("""
            INSERT OR IGNORE INTO rep_performance (
                rep_name, performance_date, calls_made, emails_sent,
                meetings_held, linkedin_messages, new_leads_generated,
                pipeline_value_added, deals_closed, revenue_closed, kpi_score
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d rep-performance rows", len(rows))


def generate_ceo_tasks(conn: sqlite3.Connection, fake: Faker, rng: random.Random, n: int) -> None:
    rep_names = [r.name for r in SALES_REPS]
    task_templates = {
        "Sales Decision": ("Approve discount for {} case", "Review pricing for {} referral",
                           "Handle objection escalation from {}", "Approve special terms for {}"),
        "Hiring":         ("Review resume for {} position", "Schedule interview for {} role",
                           "Draft job description for {}", "Evaluate candidate for {}"),
        "Strategy":       ("Review {} revenue projections", "Plan {} conference attendance",
                           "Evaluate {} market expansion", "Assess {} partnership opportunity"),
        "Approval":       ("Approve {} funding over \$50K", "Sign {} vendor contract",
                           "Authorize {} marketing spend", "Review {} compliance update"),
        "Meeting":        ("Weekly team standup", "Monthly pipeline review",
                           "1:1 with {}", "Board prep meeting"),
    }
    fillers = list(rep_names) + list(CASE_TYPES) + ["Q1", "Q2", "Q3", "Q4"]

    rows = []
    for _ in range(n):
        ttype = rng.choice(list(task_templates))
        template = rng.choice(task_templates[ttype])
        # Safe formatting: not every template has a placeholder.
        try:
            description = template.format(rng.choice(fillers))
        except (IndexError, KeyError):
            description = template

        priority = rng.choices(
            ("Critical", "High", "Medium", "Low"),
            weights=(0.10, 0.25, 0.40, 0.25), k=1,
        )[0]
        status = rng.choices(
            ("Pending", "In Progress", "Delegated", "Completed"),
            weights=(0.30, 0.20, 0.15, 0.35), k=1,
        )[0]

        created   = fake.date_between(start_date="-60d", end_date="today")
        due       = created + timedelta(days=rng.randint(1, 14))
        completed = due if status == "Completed" else None
        delegated = rng.choice(rep_names) if status == "Delegated" else None

        ai_automatable = int(
            (ttype in ("Approval", "Meeting") and priority in ("Medium", "Low"))
            or "Review" in description or "Draft" in description
        )

        est_hours    = round(rng.uniform(0.25, 4.0), 2)
        actual_hours = round(est_hours * rng.uniform(0.5, 2.0), 2) if status == "Completed" else None

        rows.append((
            ttype, description, priority, status, delegated,
            est_hours, actual_hours, created.isoformat(), due.isoformat(),
            completed.isoformat() if completed else None, ai_automatable,
        ))

    with conn:
        conn.executemany("""
            INSERT INTO ceo_tasks (
                task_type, description, priority, status, delegated_to,
                estimated_hours, actual_hours, created_date, due_date,
                completed_date, ai_automatable
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d CEO tasks", n)


def generate_linkedin_activities(conn: sqlite3.Connection, fake: Faker, rng: random.Random, days_back: int) -> None:
    today = date.today()
    post_types = ("Article", "Short Post", "Case Study", "Industry Insight")

    rows = []
    offset = 0
    while offset < days_back:
        post_date = today - timedelta(days=offset)
        if post_date.weekday() < 5:
            rows.append((
                post_date.isoformat(),
                rng.choice(post_types),
                fake.sentence(nb_words=12),
                rng.randint(200, 5_000),
                rng.randint(10, 300),
                rng.randint(5, 80),
                rng.randint(5, 25),
                rng.randint(2, 15),
                rng.randint(3, 20),
                rng.randint(1, 10),
            ))
        offset += rng.choice((2, 3))

    with conn:
        conn.executemany("""
            INSERT INTO linkedin_activities (
                post_date, post_type, content_preview,
                impressions, engagements, profile_views,
                connection_requests_sent, connection_requests_accepted,
                messages_sent, replies_received
            ) VALUES (?,?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d LinkedIn activities", len(rows))


def generate_sops(conn: sqlite3.Connection) -> None:
    sops = (
        ("Lead Intake Process",            "Sales",      "Lead Generation",      "1.0", "Active",
         "Standard procedure for receiving and qualifying new attorney leads."),
        ("Conference Follow-Up Workflow",  "Marketing",  "Conference Pipeline",  "1.0", "Active",
         "Post-conference lead capture, tiering, and follow-up sequence."),
        ("Case Submission Review",         "Operations", "Underwriting",         "1.0", "Draft",
         "Process for evaluating submitted cases for funding approval."),
        ("Funding Disbursement",           "Operations", "Funding",              "1.0", "Draft",
         "Steps for approved case funding disbursement."),
        ("Attorney Relationship Management","Sales",     "Relationship Building","1.0", "Review",
         "Guidelines for nurturing and maintaining attorney partnerships."),
        ("Weekly Sales Standup",           "Sales",      "Team Management",      "1.0", "Active",
         "Agenda and format for weekly sales team check-ins."),
        ("LinkedIn Outreach Playbook",     "Marketing",  "Digital Marketing",    "0.5", "Draft",
         "Best practices for LinkedIn engagement and content strategy."),
        ("New Rep Onboarding",             "Sales",      "Training",             "1.0", "Review",
         "30-60-90 day onboarding plan for new sales representatives."),
    )
    today = date.today().isoformat()
    rows = [(*sop, today, today, "AI RevOps System") for sop in sops]
    with conn:
        conn.executemany("""
            INSERT INTO sops (title, department, workflow_area, version, status, content,
                              created_date, last_updated, owner)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, rows)
    log.info("✅ Generated %d SOPs", len(rows))


# ─────────────────────────────────────────────────────────────
# CLI / MAIN
# ─────────────────────────────────────────────────────────────
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AI-RevOps-OS synthetic data generator.")
    p.add_argument("--reset",      action="store_true", help="Delete existing DB before generating.")
    p.add_argument("--seed",       type=int, default=RANDOM_SEED, help="Deterministic RNG seed.")
    p.add_argument("--attorneys",  type=int, default=500)
    p.add_argument("--cases",      type=int, default=1_200)
    p.add_argument("--activity-days", type=int, default=90)
    p.add_argument("--conferences",type=int, default=12)
    p.add_argument("--ceo-tasks",  type=int, default=150)
    p.add_argument("--db-path",    type=Path, default=DB_PATH, help="Override DB destination.")
    p.add_argument("-v", "--verbose", action="count", default=0)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    configure_logging()
    log.setLevel(logging.DEBUG if args.verbose else logging.INFO)

    db_path: Path = args.db_path.expanduser().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    log.info("🔧 AI-RevOps-OS Synthetic Data Generator")
    log.info("Database target: %s", db_path)

    if args.reset and db_path.exists():
        db_path.unlink()
        log.info("🗑️  Removed existing database")

    fake = Faker()
    Faker.seed(args.seed)
    rng = random.Random(args.seed)

    try:
        with db_connection(db_path) as conn:
            create_database(conn)
            generate_attorneys(conn, fake, rng, args.attorneys)
            generate_cases(conn, fake, rng, args.cases)
            generate_sales_activities(conn, fake, rng, args.activity_days)
            generate_conferences(conn, fake, rng, args.conferences)
            generate_rep_performance(conn, rng, args.activity_days)
            generate_ceo_tasks(conn, fake, rng, args.ceo_tasks)
            generate_linkedin_activities(conn, fake, rng, args.activity_days)
            generate_sops(conn)
    except sqlite3.Error:
        log.exception("Database error during generation")
        return 1
    except Exception:
        log.exception("Unexpected failure during generation")
        return 2

    size_mb = db_path.stat().st_size / (1024 * 1024)
    log.info("✅ Data generation complete — %.2f MB at %s", size_mb, db_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())