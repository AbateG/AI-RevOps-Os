# 🏗️ AI-RevOps-OS Architecture

## System Overview
AI-RevOps-OS is a modular AI Revenue Operations Operating System designed for pre-settlement legal funding companies. It demonstrates end-to-end systems thinking across sales, marketing, conferences, operations, and executive decision support.

## Architecture Diagram (Text-Based)

```text
┌─────────────────────────────────────────────────────────────────┐
│                       STREAMLIT UI LAYER                        │
│ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌─────────┐ ┌──────────┐ │
│ │Dashboard │ │  Sales   │ │Conference│ │   SOP   │ │   CEO    │ │
│ │Pipeline &│ │ Playbook │ │ Pipeline │ │Generator│ │ Briefing │ │
│ │ Accounts │ │    AI    │ │          │ │         │ │          │ │
│ └────┬─────┘ └────┬─────┘ └────┬─────┘ └───┬─────┘ └───┬──────┘ │
│      │            │            │           │           │        │
├──────┴────────────┴────────────┴───────────┴───────────┴────────┤
│                          UTILITY LAYER                          │
│      ┌──────────────┐ ┌──────────────┐ ┌──────────────────┐     │
│      │    db.py     │ │ ai_engine.py │ │    charts.py     │     │
│      │   (SQLite    │ │  (Groq API   │ │     (Plotly      │     │
│      │   queries)   │ │   wrapper)   │ │   components)    │     │
│      └──────┬───────┘ └──────┬───────┘ └──────────────────┘     │
│             │                │                                  │
├─────────────┴────────────────┴──────────────────────────────────┤
│                            DATA LAYER                           │
│  ┌──────────────────────┐   ┌────────────────────────────────┐  │
│  │   SQLite Database    │   │      YAML Prompt Library       │  │
│  │     (revops.db)      │   │  (sales, SOPs, CEO briefings)  │  │
│  │ - attorneys          │   └────────────────────────────────┘  │
│  │ - cases              │                                       │
│  │ - sales_activities   │   ┌────────────────────────────────┐  │
│  │ - conferences        │   │   Synthetic Data Generator     │  │
│  │ - rep_performance    │   │ (Faker-based, deterministic)   │  │
│  │ - ceo_tasks          │   └────────────────────────────────┘  │
│  │ - sops               │                                       │
│  │ - linkedin_activities│                                       │
│  └──────────────────────┘                                       │
├─────────────────────────────────────────────────────────────────┤
│                        EXTERNAL SERVICES                        │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │       Groq API (Free Tier) — Llama 3.3 70B Versatile      │  │
│  │       Fallback: Demo mode with structured placeholders    │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘

## Technology Stack

| Layer          | Technology        | Purpose                              |
|----------------|-------------------|--------------------------------------|
| Frontend       | Streamlit 1.38+   | Multi-page web application           |
| Visualization  | Plotly 5.18+      | Interactive charts, gauges, funnels  |
| Database       | SQLite            | Portable, zero-config data store     |
| Data Gen       | Faker + Python    | Deterministic synthetic data         |
| AI Engine      | Groq API (Free)   | Llama 3.3 70B for all AI features    |
| Data Processing| Pandas, NumPy     | Data manipulation and aggregation    |
| Prompt Mgmt    | YAML files        | Versioned, structured prompt library |
| Language       | Python 3.10+      | Core application language            |

## Module Descriptions

### Module 1: Sales Playbook AI Engine
- **Purpose:** Codify CEO sales methodology into an AI system
- **Features:** Objection handling, role-play, playbook library, onboarding
- **AI Usage:** Generates contextual scripts, coaches reps, scores performance

### Module 2: Conference-to-Cash Pipeline
- **Purpose:** Zero lead leakage from legal conferences
- **Features:** Lead management, AI follow-up sequences, ROI analysis
- **AI Usage:** Personalized follow-up generation, lead enrichment

### Module 3: Pipeline & Accountability Dashboard
- **Purpose:** Single source of truth for revenue operations
- **Features:** Funnel, scorecards, activity trends, automated alerts
- **AI Usage:** None (data-driven; anchor module)

### Module 4: Workflow & SOP Generator
- **Purpose:** Standardize all revenue workflows
- **Features:** Visual maps, AI SOP generation, library, bottleneck analysis
- **AI Usage:** Generates complete SOPs, identifies bottlenecks

### Module 5: CEO Decision Briefing
- **Purpose:** Reduce CEO workload by 50%
- **Features:** Weekly briefing, workload analysis, decision support, hiring flags
- **AI Usage:** Briefing generation, coaching plans, strategic recommendations

## Data Model

See `data/generate_synthetic_data.py` for the full schema. Key tables:

- **attorneys** (500 records) — attorney/law firm leads
- **cases** (1,200 records) — funding pipeline
- **sales_activities** (~50,000 records) — daily rep activities
- **conferences** (12 records) — legal events
- **conference_leads** (~300 records) — event-sourced contacts
- **rep_performance** (~1,300 records) — daily aggregated KPIs
- **ceo_tasks** (150 records) — executive workload
- **sops** (8 records) — standard operating procedures
- **linkedin_activities** (~45 records) — social marketing data

## Deployment Architecture

### Development
- Local SQLite database
- In-process data generation
- Streamlit dev server

### Production
- Streamlit Cloud deployment
- Environment variable configuration
- External logging (optional)

### Scalability Considerations
- SQLite suitable for <100 concurrent users
- For higher scale: migrate to PostgreSQL
- AI API calls can be rate-limited
- Cache layers for performance