<div align="center">

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=600&size=24&pause=1000&color=2563EB&center=true&vCenter=true&width=800&lines=Databricks+Partner+Multi-Agent+Research+System;5-Agent+LangGraph+Orchestration+%26+Verification;Multi-Model+Routing+(Groq+%2B+Gemini+%2B+NVIDIA+NIM)" alt="Typing SVG" />

<p>
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/LangGraph-Multi_Agent-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white" alt="LangGraph" />
  <img src="https://img.shields.io/badge/Databricks-Partner_Directory-FF3621?style=for-the-badge&logo=databricks&logoColor=white" alt="Databricks" />
  <img src="https://img.shields.io/badge/Google_Gemini-2.5_Flash-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Gemini" />
  <img src="https://img.shields.io/badge/NVIDIA_NIM-Nemotron-76B900?style=for-the-badge&logo=nvidia&logoColor=white" alt="NVIDIA NIM" />
  <img src="https://img.shields.io/badge/SQLite-Checkpoints-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
</p>

<p><strong>An autonomous two-level LangGraph multi-agent research pipeline that discovers, verifies, and enriches all 1,966 Databricks Partner Directory companies with source-quoted executive leadership (CEO, CTO), official websites, and verified business emails.</strong></p>

</div>

---

## Live Architecture & Multi-Agent Workflow

```mermaid
flowchart LR
    DIR["Databricks Partner Directory<br/>1,966 Partners (partners.json)"] --> BATCH["Directory Batch Coordinator<br/>company_researcher (CLI & Studio)"]
    BATCH --> PRE["Deterministic Pre-Fetcher<br/>/about, /leadership, /team, /contact"]
    PRE --> SUP{"1. Supervisor Agent<br/>Groq (gpt-oss-20b)"}

    SUP -->|"Verify Domain"| ID["2. Company Identity Agent<br/>Gemini 2.5 Flash-Lite"]
    ID --> SUP

    SUP -->|"Parallel Extraction"| LEAD["3. Leadership Agent<br/>Gemini 2.5 Flash"]
    SUP -->|"Parallel Extraction"| CONT["4. Contact Agent<br/>Groq (gpt-oss-20b)"]

    LEAD --> MERGE["State Merger<br/>Conflict-Free Reducers"]
    CONT --> MERGE
    MERGE --> VER["5. Verification Agent<br/>NVIDIA NIM (Nemotron-30B)"]

    VER -->|"Targeted Retry"| SUP
    VER -->|"Accepted"| OUT[("databricks_partners_full.csv<br/>evidence.json & SQLite Checkpoints")]
```

---

## Multi-Agent Routing & Verified Capabilities

| Agent / Component | Assigned Model & Provider | Role & Verification Guardrails |
| :--- | :--- | :--- |
| **1. Supervisor Agent** | **Groq** (`openai/gpt-oss-20b`) | Orchestrates per-company state, assigns tasks, triggers targeted retries, and enforces step/token budgets |
| **2. Company Identity Agent** | **Google Gemini** (`gemini-2.5-flash-lite`) | Resolves official corporate domains from directory metadata and search while preventing domain spoofing |
| **3. Leadership Agent** | **Google Gemini** (`gemini-2.5-flash`) | Extracts current **CEO** and **CTO** names from cached leadership pages and dated press announcements |
| **4. Contact Agent** | **Groq** (`openai/gpt-oss-20b`) | Extracts publicly published business emails and `mailto:` links matching verified corporate domains |
| **5. Verification Agent** | **NVIDIA NIM** (`nemotron-3-nano-omni-30b`) | Audits every claim for literal verbatim quote containment, current vs. former roles, and domain validity |
| **Resilience & Persistence** | **SQLite + Atomic CSV/JSON** | Per-company SQLite thread checkpoints (`AsyncSqliteSaver`), file locking, and automatic cross-provider `429` failover |

---

## Project Structure

```text
company-researcher/
├── src/agent/
│   ├── company_graph.py        # Per-company 5-agent LangGraph StateGraph
│   ├── partner_graph.py        # Directory-level batch orchestration graph
│   ├── agents.py               # Supervisor, Identity, Leadership, Contact & Verification agents
│   ├── providers.py            # Multi-provider routing, rate-limit backoff & cross-provider failover
│   ├── tools.py                # Cached Tavily search, web fetcher & deterministic page pre-fetcher
│   ├── verification.py         # Verbatim quote, role-currency & email domain validation rules
│   ├── batch.py                # CLI runner with SQLite checkpoints, --resume & --retry-blocked
│   └── configuration.py        # Per-agent model routes, token budgets & concurrency settings
├── tests/                      # 37 Python unit tests + 9 Node network tests
├── langgraph.json              # LangGraph Studio server configuration (company_researcher & company_agent)
├── partners.json               # Deduplicated manifest of 1,966 Databricks partners
├── databricks_partners_full.csv          # Enriched 5-column output (ceo,company_name,cto,email,website)
├── databricks_partners_full.evidence.json # Source URLs, verbatim quotes & execution audit trail
└── databricks_partners_full.summary.json  # Live coverage metrics & batch status summary
```

---

## Quick Start

### 1. Configure Environment Variables
```bash
cp .env.example .env
# Add your API keys in .env:
# GROQ_API_KEY, GEMINI_API_KEY, NVIDIA_API_KEY, TAVILY_API_KEY
```

### 2. Run the Batch Research Pipeline (CLI)
```bash
# Run or resume full collection (skips already-completed rows via SQLite checkpoints)
PYTHONPATH=src .venv/bin/python -m agent.batch --input partners.json --output databricks_partners_full.csv --workers 2

# Retry any rate-limited or search-blocked companies
PYTHONPATH=src .venv/bin/python -m agent.batch --input partners.json --output databricks_partners_full.csv --retry-blocked --workers 2 --max-retries 0
```

### 3. Launch LangGraph Studio (Visual Graph Inspection)
```bash
.venv/bin/langgraph dev --port 2025 --no-browser
# Open: https://langchain.com
```

### 4. Run Test Suite
```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
node --test tests/test_network.mjs
```
