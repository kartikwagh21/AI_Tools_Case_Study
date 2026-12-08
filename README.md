# ThesisTrail — Literature Review & Citation Audit Assistant

**Case Study No. 100 (Variant E)** | **Course:** AI and Prompt Engineering (Semester II)  
**Student:** Kartik Wagh | **Roll No:** `150096725182` | **Cohort:** Sam Altman

---

## How ThesisTrail Works (In 4 Simple Steps)

1. **Step 1 — Load Papers:** Reads 10 free `CC-BY` open-access papers on student productivity ([data/papers/all_papers.json](data/papers/all_papers.json)).
2. **Step 2 — AI Summary + Exact Quotes:** Sends a structured prompt (`v1`–`v5`) to free AI models via **Groq (`qwen/qwen3.8-27b` & `openai/gpt-oss-120b`)**, then checks that the JSON format has no missing fields.
3. **Step 3 — Python Fact Check (No AI Guessing):** Plain Python code checks every quote word-for-word against the paper text and checks every citation on **Crossref + EuropePMC** (`Correct`, `Partly correct`, `Wrong`, `Unverifiable`) + builds a Google Scholar link.
4. **Step 4 — Review Table + Human Approval:** Builds the 10-paper matrix (with `evidence_quotes`) and waits for a human researcher to click **Approved** before export.

---

## Folder Structure

```
AI Case Study/
├── app.py                   # Web demo (run with `uv run streamlit run app.py`)
├── core/                    # 3 simple Python files (prompts, verifier, experiments)
├── data/                    # 10 papers, 32 citation tests & measured results
├── deliverables/            # All 7 deliverable PDFs (including Report.pdf)
├── docs/                    # Case study brief (AI Tools Case Study.pdf)
├── scripts/                 # Paper downloader & PDF generator scripts
└── tests/                   # Automated offline unit tests
```

- **Core Code:** [core/](core) ([prompts.py](core/prompts.py), [verifier.py](core/verifier.py), [experiments.py](core/experiments.py))
- **Web Demo:** [app.py](app.py)
- **Case Study Brief:** [docs/AI Tools Case Study.pdf](docs/AI%20Tools%20Case%20Study.pdf)
- **Deliverables & Final Report:** [deliverables/](deliverables) ([Report.pdf](deliverables/Report.pdf))

---

## Quick Commands

```bash
# 1. Add your free-tier keys (Groq / Gemini)
cp .env.example .env

# 2. Run offline unit tests
uv run pytest -v

# 3. Run the 32-case citation check (no AI key needed)
uv run python -m core.experiments --audit

# 4. Run ALL live AI benchmarks (v1-v5, 10 repeat runs, tool compare, 10-paper matrix)
uv run python -m core.experiments --all --provider qwen

# 5. Rebuild all deliverable PDFs + 2-page report
uv run python scripts/generate_deliverables.py
uv run python scripts/generate_report_pdf.py

# 6. Open the interactive web demo
uv run streamlit run app.py
```

---

## AI-Use Disclosure

Uses free-tier **Qwen 3.8 27B (`qwen/qwen3.8-27b`)** and **OpenAI GPT-OSS 120B (`openai/gpt-oss-120b`)** via **Groq Cloud** (`openai` SDK, plus optional `google-genai` support) on public `CC-BY` papers and fake test citations only. No personal data or API keys are stored in Git.
