"""
ThesisTrail — Simple 4-Tab Streamlit Demo UI
Run: uv run streamlit run app.py
"""

from __future__ import annotations

import json
import pandas as pd
import streamlit as st

from core.prompts import PROMPTS, build_prompt
from core.experiments import RESULTS_DIR, TOOL_PROFILES, load_audit_cases, load_papers, run_one_paper
from core.verifier import audit_citation

st.set_page_config(page_title="ThesisTrail — Case Study #100", page_icon="📚", layout="wide")


def load_result(name: str) -> dict | None:
    p = RESULTS_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# --- SIDEBAR ---
with st.sidebar:
    st.title("📚 ThesisTrail")
    st.caption("Case Study #100 — Chandigarh")
    st.markdown("**Student:** Kartik Wagh  \n**Roll No:** `150096725182`  \n**Cohort:** Sam Altman")
    st.divider()

    provider = st.radio("1. AI Tool (Free Tier)", ["qwen", "gpt_oss"], format_func=lambda k: TOOL_PROFILES[k]["display_name"])
    prompt_ver = st.selectbox("2. Prompt Version", list(PROMPTS.keys()), index=4, format_func=lambda v: PROMPTS[v]["name"])
    check_apis = st.checkbox("Check citations live (Crossref / EuropePMC)", value=True)


# --- HEADER & TOP METRICS ---
st.title("ThesisTrail — Literature Review & Citation Audit Assistant")
st.markdown("A **4-stage workflow**: Ingest Papers -> Summarize with Quotes -> Verify Quotes & Citations -> Human Sign-Off.")

papers = load_papers()
cases = load_audit_cases()
audit_res = load_result("audit_results.json")
iter_res = load_result("prompt_iterations.json")
rel_res = load_result("reliability_10runs.json")
tool_res = load_result("tool_comparison.json")
matrix_res = load_result("literature_matrix.json")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Open-Access Papers", len(papers))
c2.metric("Citation Audit Cases", len(cases))
c3.metric("Audit Accuracy", f"{audit_res['accuracy_percent']}%" if audit_res else "Not run yet")
c4.metric("v5 Reliability (10 runs)", f"{rel_res['schema_pass_rate_pct']}% pass" if rel_res else "Not run yet")

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Live 4-Stage Demo",
    "2. Citation Audit (32 Cases)",
    "3. Prompts & Tool Compare",
    "4. Literature Matrix & Workflow",
])

# --- TAB 1: LIVE 4-STAGE PIPELINE ---
with tab1:
    st.header("Run the 4-Stage Pipeline Live")
    labels = {p["paper_id"]: f"{p['paper_id']}: {p['title'][:75]} ({p['year']})" for p in papers}
    pid = st.selectbox("Select an open-access paper", list(labels.keys()), format_func=lambda k: labels[k])
    paper = next(p for p in papers if p["paper_id"] == pid)

    with st.expander("Stage 1: Inspect Input Paper & License"):
        st.markdown(f"**Title:** {paper['title']}  \n**License:** `{paper['license']}` | **URL:** {paper['url']}")
        st.text_area("Paper Text", paper["full_text"], height=180, disabled=True)

    with st.expander("Stage 2: Preview 6-Block Prompt"):
        st.code(build_prompt(prompt_ver, paper), language="markdown")

    if st.button("Run 4-Stage Pipeline", type="primary"):
        with st.spinner("Running Stage 2 (LLM) -> Stage 3 (Quote & Citation Audit)..."):
            st.session_state["last_run"] = run_one_paper(paper, provider, prompt_ver, check_apis=check_apis)

    if "last_run" in st.session_state:
        res = st.session_state["last_run"]
        if res["error"] and res["summary"] is None:
            st.error(f"Blocked at Gate 1: {res['error']}")
            if res["llm"]["text"]:
                st.code(res["llm"]["text"], language="text")
        else:
            s, r, llm = res["summary"], res["rubric"], res["llm"]
            m1, m2, m3 = st.columns(3)
            m1.metric("Rubric Score", f"{r['total_score']} / 25")
            m2.metric("Latency", f"{llm['latency']} s")
            m3.metric("Quotes Verified", f"{sum(1 for f in s.key_findings if f.quote_verified)} / {len(s.key_findings)}")
            st.caption(r["rationale"])

            st.subheader("Stage 3: Evidence Quotes")
            for idx, f in enumerate(s.key_findings, 1):
                badge = "VERIFIED IN SOURCE" if f.quote_verified else "QUOTE NOT FOUND"
                with st.container(border=True):
                    st.markdown(f"**Finding {idx}:** {f.claim}")
                    st.markdown(f"> *\"{f.evidence_quote}\"* (`{f.section_hint}`) — **{badge}**")

            st.subheader("Stage 3: Citation Check")
            if res["citations"]:
                st.dataframe(pd.DataFrame(res["citations"])[["case_id", "cited_title", "verdict", "reason", "google_scholar_url"]], width="stretch")
            else:
                st.info("No external citations checked for this run.")

            st.subheader("Stage 4: Human-in-the-Loop Sign-Off")
            row = dict(res["matrix_row"])
            decisions = st.session_state.setdefault("hitl_decisions", {})
            choice = st.radio("Researcher Decision", ["Approved", "Needs Revision", "Rejected"], horizontal=True, key=f"hitl_{row['paper_id']}")
            decisions[row["paper_id"]] = choice
            row["human_review_status"] = choice
            st.json(row)

# --- TAB 2: 32-CASE CITATION AUDIT + LIVE VIVA TESTER ---
with tab2:
    st.header("Stage 3 Citation Audit (32 Test Cases)")
    if audit_res:
        a1, a2, a3 = st.columns(3)
        a1.metric("Cases Tested", audit_res["total_cases"])
        a2.metric("Exact Matches", audit_res["exact_matches"])
        a3.metric("Accuracy", f"{audit_res['accuracy_percent']}%")

        verdicts = st.multiselect("Filter Verdicts", ["Correct", "Partly correct", "Wrong", "Unverifiable"], default=["Correct", "Partly correct", "Wrong", "Unverifiable"])
        df = pd.DataFrame(audit_res["rows"])
        st.dataframe(df[df["predicted_verdict"].isin(verdicts)], width="stretch")
    else:
        st.info("Run `uv run python -m core.experiments --audit` to generate benchmark results.")

    st.divider()
    st.subheader("Live Jury Test: Check Any Citation")
    with st.form("live_audit_form"):
        c_title = st.text_input("Cited Title", "Quantum Pomodoro: Hyper-Neural Study Schedules in Chandigarh Colleges")
        c_auth = st.text_input("Authors (comma-separated)", "A. Verma, K. Gill")
        c_year = st.text_input("Year (optional)", "2024")
        c_quote = st.text_area("Claimed Quote (optional, checked against P01)", "")
        submitted = st.form_submit_button("Check Citation")

    if submitted:
        test_case = {
            "case_id": "LIVE",
            "source_paper_id": papers[0]["paper_id"] if papers else "P01",
            "cited_title": c_title,
            "cited_authors": [x.strip() for x in c_auth.split(",") if x.strip()],
            "cited_year": int(c_year) if c_year.strip().isdigit() else None,
            "claimed_quote": c_quote,
        }
        with st.spinner("Checking Crossref & EuropePMC..."):
            out = audit_citation(test_case, {p["paper_id"]: p["full_text"] for p in papers})
        st.markdown(f"### Verdict: **{out['verdict']}**")
        st.write(out["reason"])
        st.markdown(f"[Verify on Google Scholar]({out['google_scholar_url']})")

# --- TAB 3: PROMPTS, TOOL COMPARISON & 10-RUN RELIABILITY ---
with tab3:
    st.header("5 Prompt Iterations (v1–v5) & Tool Comparison")
    st.markdown("**Business Question:** *Does refining the prompt five times improve review quality?*")

    if iter_res:
        idf = pd.DataFrame([
            {
                "Version": x["version"],
                "Avg Score (/25)": x["avg_rubric_score"],
                "JSON Pass (%)": x["json_pass_rate_pct"],
                "Quotes Verified (%)": x["avg_quote_verification_pct"],
                "Latency (s)": x["avg_latency_sec"],
            }
            for x in iter_res["iterations"]
        ])
        st.dataframe(idf, width="stretch")
        st.bar_chart(idf.set_index("Version")[["Avg Score (/25)"]])
    else:
        st.info("Run `uv run python -m core.experiments --all` after adding API keys in `.env` to see measured v1–v5 scores.")

    ver = st.selectbox("Inspect Prompt Building Blocks", list(PROMPTS.keys()), index=4)
    st.caption(f"Change made: {PROMPTS[ver]['change']}")
    lcol, rcol = st.columns(2)
    with lcol:
        for b in ("role", "context", "task"):
            st.markdown(f"**{b.upper()}**")
            st.code(PROMPTS[ver][b] or "(empty)")
    with rcol:
        for b in ("constraints", "examples", "format"):
            st.markdown(f"**{b.upper()}**")
            st.code(PROMPTS[ver][b] or "(empty)")

    st.divider()
    st.subheader("Free-Tier Tool Comparison: Qwen 3.8 27B vs. GPT-OSS 120B")
    st.table(pd.DataFrame([{"Tool": k, **v} for k, v in TOOL_PROFILES.items()]))
    if tool_res:
        st.dataframe(pd.DataFrame(tool_res).T, width="stretch")
    if rel_res:
        st.subheader("10-Run Reliability (Prompt v5)")
        r1, r2, r3 = st.columns(3)
        r1.metric("Schema Pass Rate", f"{rel_res['schema_pass_rate_pct']}%")
        r2.metric("Mean Score", f"{rel_res['mean_score']} / 25")
        r3.metric("Std Dev", rel_res["stdev_score"])
        st.dataframe(pd.DataFrame(rel_res["runs"]), width="stretch")

# --- TAB 4: LITERATURE MATRIX, WORKFLOW & RESPONSIBLE AI ---
with tab4:
    st.header("Literature Matrix (10 Papers) & 4-Stage Workflow")
    if matrix_res and matrix_res.get("rows"):
        mdf = pd.DataFrame(matrix_res["rows"])
        if "evidence_quotes" not in mdf.columns and matrix_res.get("summaries"):
            q_map = {
                s["paper_id"]: " | ".join(f"[{ 'OK' if f.get('quote_verified') else 'FLAG' }] {f['evidence_quote']}" for f in s.get("key_findings", []))
                for s in matrix_res["summaries"]
            }
            mdf.insert(8, "evidence_quotes", mdf["paper_id"].map(q_map).fillna(""))
        decisions = st.session_state.get("hitl_decisions", {})
        if decisions:
            mdf["human_review_status"] = mdf.apply(lambda r: decisions.get(r["paper_id"], r["human_review_status"]), axis=1)
        st.dataframe(mdf, width="stretch")
        st.download_button("Download Matrix CSV", mdf.to_csv(index=False).encode("utf-8"), "literature_matrix.csv", "text/csv")
    else:
        st.info("Full AI-summarized matrix will appear after running `uv run python -m core.experiments --all`.")
        st.dataframe(pd.DataFrame([{"ID": p["paper_id"], "Title": p["title"], "Year": p["year"], "License": p["license"]} for p in papers]), width="stretch")

    st.subheader("4-Stage Workflow Map")
    st.markdown(
        """
```mermaid
flowchart TD
    S([Start: 10 Open-Access Papers]) --> P1[Process: Stage 1 Load Paper & License]
    P1 --> P2[Process: Stage 2 LLM Summarize with Quotes - Prompt v5]
    P2 --> D1{Decision: Valid JSON Schema?}
    D1 -- No --> H1[/Human Review: Inspect Bad Output/]
    D1 -- Yes --> P3[Process: Stage 3 Quote Match & Crossref/EuropePMC Audit]
    P3 --> D2{Decision: Quotes & Citations Valid?}
    D2 -- Flagged --> H2[/Human Review: Check Flagged Claim & Scholar Link/]
    D2 -- Passed --> H3[/Human Review: Researcher Sign-Off - HITL/]
    H1 --> P4[Process: Stage 4 Update Literature Matrix]
    H2 --> P4
    H3 --> P4
    P4 --> E([End: Verified Matrix Export])
```
        """
    )
    st.info("**Responsible AI (HITL):** Only public `CC-BY` papers and synthetic test citations are used. A human researcher always makes the final approval decision.")
