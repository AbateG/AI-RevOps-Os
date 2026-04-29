# 📊 AI-RevOps-OS: KPI Framework

## KPIs Tracked (Mapped to Job Description)

### Sales KPIs

| KPI                          | Target           | Module            | Measurement                      |
|------------------------------|------------------|-------------------|----------------------------------|
| Daily Calls per Rep          | 25               | Dashboard         | `rep_performance.calls_made`     |
| Daily Emails per Rep         | 40               | Dashboard         | `rep_performance.emails_sent`    |
| Weekly Meetings per Rep      | 8                | Dashboard         | `rep_performance.meetings_held`  |
| Monthly New Leads            | 50               | Dashboard         | `rep_performance.new_leads`      |
| Pipeline Conversion Rate     | 15%              | Dashboard         | Funded / Total Submitted         |
| Rep KPI Composite Score      | 75/100           | Dashboard         | Weighted composite               |

### Conference & Marketing KPIs

| KPI                              | Target | Module     | Measurement                          |
|----------------------------------|--------|------------|--------------------------------------|
| Post-Conference Follow-Up Rate   | 95%+   | Conference | Contacted / Total Captured           |
| Follow-Up SLA (within 7 days)    | 90%+   | Conference | Contacted within 7d / Total          |
| Conference ROI                   | 100%+  | Conference | (Revenue - Cost) / Cost * 100        |
| Cost per Lead                    | <$200  | Conference | Total Cost / Leads Captured          |

### Operational KPIs

| KPI                           | Target     | Module    | Measurement                          |
|-------------------------------|------------|-----------|--------------------------------------|
| Average Days to Fund          | 14 days    | Dashboard | `date_funded - date_submitted`       |
| Stalled Deal Count            | <10        | Dashboard | `cases.is_stalled = 1`               |
| SOP Completeness              | 100%       | SOP       | Active SOPs / Target SOPs            |
| Sales Dashboard Deploy        | 21 days    | Dashboard | Project timeline                     |
| Sales Playbook Deploy         | 30 days    | Playbook  | Project timeline                     |

### CEO Workload KPIs

| KPI                              | Target | Module  | Measurement                        |
|----------------------------------|--------|---------|------------------------------------|
| CEO Time Reduction               | 50%+   | CEO     | AI-automatable hours / Total hours |
| AI-Automatable Tasks Identified  | 40%+   | CEO     | `ceo_tasks.ai_automatable`         |
| Pending CEO Decisions            | <5     | CEO     | Open critical/high tasks           |

## How KPIs Are Calculated

### Rep KPI Composite Score (0-100)

```text
call_score    = min(calls / 25, 1.0) × 25
email_score   = min(emails / 40, 1.0) × 25
meeting_score = min(meetings / 1.6, 1.0) × 25 (8/week ÷ 5 days)
deal_score    = min(deals / 1, 1.0) × 25
─────────────────────────────────────────
KPI Score     = call_score + email_score + meeting_score + deal_score
```

### Alert Thresholds

* **🔴 Underperforming Rep**: KPI < 50 for trailing 7 days
* **🟡 Watch Rep**: KPI < 60 or declining >10 points week-over-week
* **🔴 Stalled Deal**: >14 days in pre-funding pipeline stage
* **🔴 Critical Stalled**: Stalled + funding_amount > $30,000
* **⚠️ Overdue Follow-Up**: Conference lead pending >7 days