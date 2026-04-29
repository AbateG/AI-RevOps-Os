# ⚡ AI-RevOps-OS

### AI Revenue Operations Operating System for Pre-Settlement Legal Funding

> **"I built an AI-powered RevOps operating system for pre-settlement funding 
> firms that codifies founder-led sales, automates conference follow-up, tracks 
> pipeline health, generates SOPs, and gives leadership real-time visibility 
> into revenue operations."**

---

## 🎯 What This Is

AI-RevOps-OS is a **complete, end-to-end revenue operations prototype** built 
with zero cost using open-source tools. It demonstrates how AI can be deployed 
across sales, marketing, operations, and executive support to systemize revenue 
operations and reduce CEO workload at a pre-settlement legal funding company.

**This is not a dashboard. This is not a chatbot. This is a full operating system.**

---

## 🧩 Five Core Modules

| # | Module | Purpose | Key Feature |
|---|--------|---------|-------------|
| 1 | **Sales Playbook AI** | Codify CEO sales methodology | AI objection handling + role-play coach |
| 2 | **Conference Pipeline** | Zero lead leakage from events | AI follow-up sequence generator + ROI tracking |
| 3 | **Pipeline Dashboard** | Single source of truth | Real-time KPIs, scorecards, and automated alerts |
| 4 | **SOP Generator** | Standardize all workflows | AI-powered SOP creation + bottleneck detection |
| 5 | **CEO Briefing** | Reduce executive workload 50% | AI decision support + weekly report generator |

---

## 🛠️ Tech Stack

| Component | Technology |
|-----------|------------|
| Frontend | Streamlit |
| Visualization | Plotly |
| Database | SQLite |
| AI Engine | Groq API (Llama 3.3 70B) — Free Tier |
| Data Generation | Python + Faker |
| Data Processing | Pandas, NumPy |
| Prompt Management | YAML |
| Language | Python 3.10+ |

**Total Cost: \$0.00**

---

## ⚠️ Important Disclaimers

**Portfolio Project Notice**: This is a personal portfolio project created to demonstrate programming and AI integration skills. It is not intended for commercial use, production deployment, or any business purposes.

- **Synthetic Data**: All data is artificially generated and does not represent real individuals, companies, or transactions.
- **No Real Entities**: References to industries or concepts are generic and fictional.
- **No Warranties**: Provided "as is" with no guarantees. Use at your own risk.
- **API Keys Required**: Obtain your own Groq API key; no keys are included.
- **Educational Only**: For learning and demonstration purposes only.

See [LICENSE](LICENSE) for full legal details.

---

## 🚀 Quick Start

### 1. Clone the Repository
```bash
git clone https://github.com/yourusername/AI-RevOps-OS.git
cd AI-RevOps-OS

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the Application
```bash
streamlit run app.py
```

The app will automatically generate synthetic data on first run.

---

## 🔧 Configuration

### Environment Variables
Create a `.env` file or set environment variables:

- `GROQ_API_KEY`: Your Groq API key (optional, app works in demo mode)
- `LOG_LEVEL`: Logging level (INFO, DEBUG, etc.)
- `DEBUG`: Enable debug mode (true/false)

### Streamlit Configuration
Edit `.streamlit/config.toml` for production settings.

---

## 🐛 Troubleshooting

### Common Issues

1. **Database Generation Fails**
   - Ensure write permissions in the project directory
   - Check Python version (3.10+ required)
   - Run manually: `python data/generate_synthetic_data.py`

2. **AI Features Not Working**
   - Verify `GROQ_API_KEY` is set
   - Check internet connection
   - App falls back to demo mode automatically

3. **Performance Issues**
   - Clear browser cache
   - Regenerate database from sidebar
   - Check system resources

4. **Import Errors**
   - Install dependencies: `pip install -r requirements.txt`
   - Ensure you're in the project root directory

### Logs
Check logs in `logs/` directory or console output for detailed error information.

---

## 🚢 Deployment

### Streamlit Cloud
1. Push to GitHub
2. Connect repository to Streamlit Cloud
3. Set secrets: `GROQ_API_KEY`
4. Deploy

### Local Production
```bash
pip install gunicorn
gunicorn --bind 0.0.0.0:8000 -w 4 app:st