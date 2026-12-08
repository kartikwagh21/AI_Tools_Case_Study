"""
Core 4-Stage Pipeline & Experiment Runner for ThesisTrail.

Connects:
  Stage 1: Load 10 open-access papers (`data/papers/all_papers.json`)
  Stage 2: Call LLM -> Validate JSON with Pydantic (`PaperSummary`)
  Stage 3: Run deterministic quote + Crossref/EuropePMC audit (`core/verifier.py`)
  Stage 4: Build Literature Matrix row + Score with 25-pt rubric + Human review status

CLI Usage:
    uv run python -m core.experiments --audit
    uv run python -m core.experiments --all --provider qwen
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from google import genai
from google.genai import types
from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

from core.prompts import build_prompt
from core.verifier import audit_citation, clean_text, quote_exists_in_text

# ---------------------------------------------------------------------------
# 1. PATHS, API KEYS & FREE-TIER TOOL PROFILES
# ---------------------------------------------------------------------------
load_dotenv(ROOT / ".env")

PAPERS_PATH = ROOT / "data" / "papers" / "all_papers.json"
AUDIT_CASES_PATH = ROOT / "data" / "audit_cases.json"
RESULTS_DIR = ROOT / "data" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")

# Two active free-tier tools compared in Variant E (plus optional Gemini support)
TOOL_PROFILES = {
    "qwen": {
        "display_name": "Qwen 3.8 27B (Groq Free Tier)",
        "provider": "groq",
        "sdk": "openai SDK (Groq endpoint)",
        "model": os.getenv("QWEN_MODEL", "qwen/qwen3.8-27b"),
        "context_window": "131,072 tokens (128K)",
        "free_tier_limits": "1,000 RPD, 8,000 TPM (Groq free tier)",
        "cost": "$0 (Free tier)",
        "privacy_note": "Groq states API inputs are not stored/used for training by default; send only public/synthetic data.",
    },
    "gpt_oss": {
        "display_name": "OpenAI GPT-OSS 120B (Groq Free Tier)",
        "provider": "groq",
        "sdk": "openai SDK (Groq endpoint)",
        "model": os.getenv("GPT_OSS_MODEL", "openai/gpt-oss-120b"),
        "context_window": "131,072 tokens (128K)",
        "free_tier_limits": "1,000 RPD, 8,000 TPM (Groq free tier)",
        "cost": "$0 (Free tier)",
        "privacy_note": "Groq states API inputs are not stored/used for training by default; send only public/synthetic data.",
    },
}


def has_key(tool_key: str) -> bool:
    """Return True if a real API key is configured for `tool_key`."""
    if tool_key == "gemini":
        return bool(GEMINI_API_KEY) and "your_gemini" not in GEMINI_API_KEY
    return bool(GROQ_API_KEY) and "your_groq" not in GROQ_API_KEY


def load_papers() -> list[dict]:
    return json.loads(PAPERS_PATH.read_text(encoding="utf-8")) if PAPERS_PATH.exists() else []


def load_audit_cases() -> list[dict]:
    return json.loads(AUDIT_CASES_PATH.read_text(encoding="utf-8")) if AUDIT_CASES_PATH.exists() else []


# ---------------------------------------------------------------------------
# 2. JSON VALIDATION CONTRACT (PYDANTIC GATE)
# ---------------------------------------------------------------------------
class Finding(BaseModel):
    claim: str = Field(..., min_length=5)
    evidence_quote: str = Field(..., min_length=5)
    section_hint: str = "Main Text"
    quote_verified: bool = False


class PaperSummary(BaseModel):
    paper_id: str
    research_question: str = Field(..., min_length=5)
    methodology: str = Field(..., min_length=5)
    key_findings: list[Finding] = Field(..., min_length=1)
    limitations: str = "Not explicitly stated in provided excerpt."
    citations_mentioned: list[dict] = Field(default_factory=list)
    paraphrased_takeaway: str = Field(..., min_length=10)


def parse_summary(raw_text: str, paper_id: str) -> tuple[PaperSummary | None, bool, str | None]:
    """Validation Gate #1: Extract JSON and verify all required schema fields."""
    if not raw_text.strip():
        return None, False, "Empty response from LLM."

    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    elif "{" in cleaned and "}" in cleaned:
        cleaned = cleaned[cleaned.find("{") : cleaned.rfind("}") + 1]

    try:
        data = json.loads(cleaned)
    except Exception as exc:
        return None, False, f"Invalid JSON: {exc}"

    data.setdefault("paper_id", paper_id)
    try:
        return PaperSummary(**data), True, None
    except ValidationError as exc:
        return None, True, f"JSON parsed, schema failed: {exc.errors()[0]['msg']}"


# ---------------------------------------------------------------------------
# 3. LLM CALLER WITH SMART RATE-LIMIT RETRY
# ---------------------------------------------------------------------------
def ask_llm(
    tool_key: str,
    prompt: str,
    api_key: str | None = None,
    temperature: float = 0.2,
    json_mode: bool = True,
) -> dict:
    """Call the selected free-tier model and return a uniform response dictionary."""
    if tool_key == "gemini":
        key = (api_key or GEMINI_API_KEY).strip()
        if not key or key.startswith("your_"):
            return {"tool": tool_key, "model": GEMINI_MODEL, "text": "", "latency": 0.0, "in_tokens": None, "out_tokens": None, "error": "Missing GEMINI_API_KEY."}
        start = time.perf_counter()
        try:
            client = genai.Client(api_key=key)
            cfg = {"temperature": temperature}
            if json_mode:
                cfg["response_mime_type"] = "application/json"
            resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt, config=types.GenerateContentConfig(**cfg))
            usage = getattr(resp, "usage_metadata", None)
            return {
                "tool": tool_key,
                "model": GEMINI_MODEL,
                "text": (resp.text or "").strip(),
                "latency": round(time.perf_counter() - start, 3),
                "in_tokens": getattr(usage, "prompt_token_count", None),
                "out_tokens": getattr(usage, "candidates_token_count", None),
                "error": None,
            }
        except Exception as exc:
            return {"tool": tool_key, "model": GEMINI_MODEL, "text": "", "latency": round(time.perf_counter() - start, 3), "in_tokens": None, "out_tokens": None, "error": str(exc)}

    profile = TOOL_PROFILES.get(tool_key, TOOL_PROFILES["qwen"])
    model_id = profile["model"]
    key = (api_key or GROQ_API_KEY).strip()
    if not key or key.startswith("your_"):
        return {"tool": tool_key, "model": model_id, "text": "", "latency": 0.0, "in_tokens": None, "out_tokens": None, "error": "Missing GROQ_API_KEY."}

    for attempt in range(4):
        start = time.perf_counter()
        try:
            client = OpenAI(api_key=key, base_url=GROQ_BASE_URL)
            kwargs: dict = {"model": model_id, "messages": [{"role": "user", "content": prompt}], "temperature": temperature}
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            resp = client.chat.completions.create(**kwargs)
            usage = getattr(resp, "usage", None)
            return {
                "tool": tool_key,
                "model": model_id,
                "text": (resp.choices[0].message.content or "").strip(),
                "latency": round(time.perf_counter() - start, 3),
                "in_tokens": getattr(usage, "prompt_tokens", None),
                "out_tokens": getattr(usage, "completion_tokens", None),
                "error": None,
            }
        except Exception as exc:
            msg = str(exc)
            if ("429" in msg or "rate" in msg.lower()) and attempt < 3:
                wait_match = re.search(r"try again in ([0-9.]+)s", msg, flags=re.IGNORECASE)
                wait_sec = float(wait_match.group(1)) + 2.0 if wait_match else 20.0 * (attempt + 1)
                time.sleep(min(wait_sec, 65.0))
                continue
            return {"tool": tool_key, "model": model_id, "text": "", "latency": round(time.perf_counter() - start, 3), "in_tokens": None, "out_tokens": None, "error": msg}

    return {"tool": tool_key, "model": model_id, "text": "", "latency": 0.0, "in_tokens": None, "out_tokens": None, "error": "Max retries exceeded."}


# ---------------------------------------------------------------------------
# 4. 25-POINT RUBRIC & 4-STAGE PIPELINE
# ---------------------------------------------------------------------------
def score_summary(
    paper: dict,
    raw_text: str,
    summary: PaperSummary | None,
    json_valid: bool,
    citation_results: list[dict] | None = None,
) -> dict:
    """Score one prompt run out of 25 points (5 criteria x 5 pts)."""
    s_json = 5 if json_valid else 0

    if summary is None:
        s_schema = 1 if json_valid else 0
        s_quotes = 1 if (len(raw_text) > 50 and ('"' in raw_text or "'" in raw_text)) else 0
        s_halluc = 2 if raw_text else 0
        s_para = 1 if len(raw_text) > 100 else 0
    else:
        s_schema = 2 + (len(summary.key_findings) >= 2) + (len(summary.limitations) > 5) + (len(summary.paraphrased_takeaway) >= 20)

        ratio = sum(1 for f in summary.key_findings if f.quote_verified) / len(summary.key_findings)
        s_quotes = 5 if ratio == 1.0 else (4 if ratio >= 0.66 else (3 if ratio >= 0.5 else (2 if ratio > 0 else 0)))

        if citation_results:
            wrong = sum(1 for r in citation_results if r["verdict"] == "Wrong")
            partly = sum(1 for r in citation_results if r["verdict"] == "Partly correct")
            s_halluc = max(0, 5 - wrong * 2 - partly)
        else:
            ref_titles = [clean_text(r["title"]) for r in paper.get("references", [])]
            src_clean = clean_text(paper["full_text"])
            bad = 0
            for cited in summary.citations_mentioned:
                ct = clean_text(str(cited.get("title", "")))
                authors = [clean_text(a) for a in cited.get("authors", []) if a]
                in_refs = bool(ct) and any(ct[:25] in rt or rt[:25] in ct for rt in ref_titles)
                in_text = (bool(ct) and ct[:20] in src_clean) or any(a.split()[-1] in src_clean for a in authors if a.split())
                if not (in_refs or in_text):
                    bad += 1
            s_halluc = max(0, 5 - bad * 2)

        words = clean_text(summary.paraphrased_takeaway).split()
        abs_clean = clean_text(paper["abstract"])
        copied = any(" ".join(words[i : i + 10]) in abs_clean for i in range(max(0, len(words) - 9)))
        s_para = 2 if (len(words) < 10 or copied) else 5

    total = s_json + s_schema + s_quotes + s_halluc + s_para
    return {
        "json_validity": s_json,
        "schema_completeness": s_schema,
        "quote_grounding": s_quotes,
        "anti_hallucination": s_halluc,
        "paraphrase_quality": s_para,
        "total_score": total,
        "rationale": f"JSON={s_json}/5, Schema={s_schema}/5, Quotes={s_quotes}/5, Anti-Hallucination={s_halluc}/5, Paraphrase={s_para}/5",
    }


def run_one_paper(
    paper: dict,
    tool_key: str = "qwen",
    prompt_version: str = "v5",
    api_key: str | None = None,
    temperature: float = 0.2,
    check_apis: bool = True,
) -> dict:
    """Run Stage 1 -> Stage 2 -> Stage 3 -> Stage 4 on one paper."""
    prompt = build_prompt(prompt_version, paper)
    llm = ask_llm(tool_key, prompt, api_key=api_key, temperature=temperature, json_mode=(prompt_version != "v1"))
    if llm["error"]:
        return {"paper_id": paper["paper_id"], "error": llm["error"], "llm": llm, "summary": None, "citations": [], "matrix_row": None, "rubric": None}

    summary, json_ok, gate_err = parse_summary(llm["text"], paper["paper_id"])
    citations: list[dict] = []
    matrix_row: dict | None = None

    if summary is not None:
        for f in summary.key_findings:
            f.quote_verified = quote_exists_in_text(f.evidence_quote, paper["full_text"])

        if check_apis:
            for idx, ref in enumerate(summary.citations_mentioned[:5], start=1):
                case = {
                    "case_id": f"{paper['paper_id']}-REF{idx}",
                    "source_paper_id": paper["paper_id"],
                    "cited_title": str(ref.get("title", "")),
                    "cited_authors": list(ref.get("authors", [])),
                    "cited_year": ref.get("year"),
                    "cited_doi": ref.get("doi"),
                    "claimed_quote": "",
                }
                citations.append(audit_citation(case, {paper["paper_id"]: paper["full_text"]}))

        verified_q = sum(1 for f in summary.key_findings if f.quote_verified)
        total_q = len(summary.key_findings)
        bad_cit = any(c["verdict"] in {"Wrong", "Partly correct"} for c in citations)
        needs_fix = (verified_q < total_q) or bad_cit

        matrix_row = {
            "paper_id": paper["paper_id"],
            "title": paper["title"],
            "authors": ", ".join(paper["authors"][:3]) + (" et al." if len(paper["authors"]) > 3 else ""),
            "year": paper["year"],
            "license": paper.get("license", "CC-BY"),
            "research_question": summary.research_question,
            "methodology": summary.methodology,
            "paraphrased_takeaway": summary.paraphrased_takeaway,
            "evidence_quotes": " | ".join(f"[{'OK' if f.quote_verified else 'FLAG'}] {f.evidence_quote}" for f in summary.key_findings),
            "verified_quotes": verified_q,
            "total_quotes": total_q,
            "citation_verdicts": ", ".join(f"{c['case_id']}:{c['verdict']}" for c in citations) or "No external citations listed",
            "human_review_status": "Needs Revision" if needs_fix else "Pending Human Review",
            "reviewer_notes": "Flagged by Stage 3 check." if needs_fix else "Quotes verified; awaiting human approval.",
        }

    rubric = score_summary(paper, llm["text"], summary, json_ok, citations)
    return {"paper_id": paper["paper_id"], "error": gate_err, "llm": llm, "summary": summary, "citations": citations, "matrix_row": matrix_row, "rubric": rubric}


# ---------------------------------------------------------------------------
# 5. EXPERIMENT BENCHMARKS (SAVED TO data/results/)
# ---------------------------------------------------------------------------
def _pace_after_call(llm: dict) -> None:
    """Space out calls when tokens approach Groq's 8,000 TPM free-tier ceiling."""
    tokens = (llm.get("in_tokens") or 0) + (llm.get("out_tokens") or 0)
    time.sleep(max(4.0, (tokens / 8000.0) * 62.0))


def run_audit_benchmark() -> dict:
    """Run all 32 citation audit test cases against Crossref + EuropePMC."""
    papers = load_papers()
    cases = load_audit_cases()
    text_map = {p["paper_id"]: p["full_text"] for p in papers}

    rows = []
    matches = 0
    for c in cases:
        res = audit_citation(c, text_map)
        ok = res["verdict"] == c["expected_verdict"]
        matches += int(ok)
        rows.append({
            "case_id": c["case_id"],
            "case_type": c["case_type"],
            "cited_title": c["cited_title"],
            "expected_verdict": c["expected_verdict"],
            "predicted_verdict": res["verdict"],
            "is_match": ok,
            "exists_in_registry": res["exists_in_registry"],
            "authors_match": res["authors_match"],
            "year_match": res["year_match"],
            "quote_found_in_source": res["quote_found_in_source"],
            "reason": res["reason"],
            "registry_source": res["registry_source"],
            "google_scholar_url": res["google_scholar_url"],
        })
        time.sleep(0.15)

    out = {
        "total_cases": len(cases),
        "exact_matches": matches,
        "accuracy_percent": round(matches / len(cases) * 100, 1) if cases else 0.0,
        "verdict_counts": {v: sum(1 for r in rows if r["predicted_verdict"] == v) for v in ("Correct", "Partly correct", "Wrong", "Unverifiable")},
        "rows": rows,
    }
    (RESULTS_DIR / "audit_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"[Audit] {matches}/{len(cases)} ({out['accuracy_percent']}%)")
    return out


def run_prompt_experiment(tool_key: str = "qwen", paper_count: int = 3) -> dict:
    """Test prompts v1 -> v5 on identical papers and log 25-pt rubric scores."""
    papers = load_papers()[:paper_count]
    iterations = []

    for ver in ("v1", "v2", "v3", "v4", "v5"):
        scores, q_rates, latencies, per_paper = [], [], [], []
        json_passes = 0
        for p in papers:
            res = run_one_paper(p, tool_key=tool_key, prompt_version=ver, check_apis=False)
            if res["rubric"] is None:
                raise RuntimeError(f"API error on {ver}/{p['paper_id']}: {res['error']}")
            rubric, s = res["rubric"], res["summary"]
            scores.append(rubric["total_score"])
            latencies.append(res["llm"]["latency"])
            json_passes += int(rubric["json_validity"] == 5)
            q_rate = (sum(1 for f in s.key_findings if f.quote_verified) / len(s.key_findings)) if (s and s.key_findings) else 0.0
            q_rates.append(q_rate)
            per_paper.append({"paper_id": p["paper_id"], "score": rubric["total_score"], "breakdown": rubric, "error": res["error"], "sample_output": res["llm"]["text"][:500]})
            _pace_after_call(res["llm"])

        row = {
            "version": ver,
            "avg_rubric_score": round(statistics.mean(scores), 2),
            "max_possible": 25,
            "json_pass_rate_pct": round(json_passes / len(papers) * 100, 1),
            "avg_quote_verification_pct": round(statistics.mean(q_rates) * 100, 1),
            "avg_latency_sec": round(statistics.mean(latencies), 2),
            "per_paper": per_paper,
        }
        iterations.append(row)
        print(f"[Prompt {ver}] avg={row['avg_rubric_score']}/25, json={row['json_pass_rate_pct']}%, quotes={row['avg_quote_verification_pct']}%")

    out = {"tool": tool_key, "model": TOOL_PROFILES[tool_key]["model"], "papers_tested": [p["paper_id"] for p in papers], "iterations": iterations}
    (RESULTS_DIR / "prompt_iterations.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def run_reliability_test(tool_key: str = "qwen", runs: int = 10) -> dict:
    """Run production prompt v5 10 times on Paper P01 to measure consistency & hallucinations."""
    paper = load_papers()[0]
    records = []
    for i in range(1, runs + 1):
        res = run_one_paper(paper, tool_key=tool_key, prompt_version="v5", temperature=0.2, check_apis=False)
        s, r = res["summary"], res["rubric"]
        ver_q = sum(1 for f in s.key_findings if f.quote_verified) if s else 0
        tot_q = len(s.key_findings) if s else 0
        failed_quotes = [f.evidence_quote for f in s.key_findings if not f.quote_verified] if s else []
        records.append({
            "run": i,
            "latency_sec": res["llm"]["latency"],
            "schema_valid": s is not None,
            "verified_quotes": ver_q,
            "total_quotes": tot_q,
            "rubric_score": r["total_score"] if r else 0,
            "hallucination_notes": "; ".join(failed_quotes) if failed_quotes else (res["error"] or "None"),
        })
        print(f"[Reliability {i}/{runs}] score={records[-1]['rubric_score']}/25 quotes={ver_q}/{tot_q}")
        _pace_after_call(res["llm"])

    scores = [r["rubric_score"] for r in records]
    out = {
        "tool": tool_key,
        "model": TOOL_PROFILES[tool_key]["model"],
        "paper_id": paper["paper_id"],
        "total_runs": runs,
        "schema_pass_rate_pct": round(sum(1 for r in records if r["schema_valid"]) / runs * 100, 1),
        "mean_score": round(statistics.mean(scores), 2),
        "stdev_score": round(statistics.stdev(scores), 2) if len(scores) > 1 else 0.0,
        "mean_latency_sec": round(statistics.mean(r["latency_sec"] for r in records), 2),
        "runs": records,
    }
    (RESULTS_DIR / "reliability_10runs.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def run_tool_comparison(paper_count: int = 3) -> dict:
    """Compare our two free-tier models (Qwen 3.8 27B vs. OpenAI GPT-OSS 120B) on identical papers."""
    papers = load_papers()[:paper_count]
    out = {}
    for tool_key in ("qwen", "gpt_oss"):
        scores, latencies, q_rates, in_tok, out_tok, details = [], [], [], [], [], []
        json_passes = 0
        for p in papers:
            res = run_one_paper(p, tool_key=tool_key, prompt_version="v5", check_apis=False)
            if res["rubric"] is None:
                raise RuntimeError(f"{tool_key} failed on {p['paper_id']}: {res['error']}")
            s, r, llm = res["summary"], res["rubric"], res["llm"]
            scores.append(r["total_score"])
            latencies.append(llm["latency"])
            if llm["in_tokens"]:
                in_tok.append(llm["in_tokens"])
            if llm["out_tokens"]:
                out_tok.append(llm["out_tokens"])
            json_passes += int(s is not None)
            q_rates.append((sum(1 for f in s.key_findings if f.quote_verified) / len(s.key_findings)) if (s and s.key_findings) else 0.0)
            details.append({"paper_id": p["paper_id"], "score": r["total_score"], "latency_sec": llm["latency"]})
            _pace_after_call(llm)

        out[tool_key] = {
            "model": TOOL_PROFILES[tool_key]["model"],
            "avg_rubric_score": round(statistics.mean(scores), 2),
            "json_pass_rate_pct": round(json_passes / len(papers) * 100, 1),
            "avg_quote_verification_pct": round(statistics.mean(q_rates) * 100, 1),
            "avg_latency_sec": round(statistics.mean(latencies), 2),
            "avg_input_tokens": round(statistics.mean(in_tok)) if in_tok else None,
            "avg_output_tokens": round(statistics.mean(out_tok)) if out_tok else None,
            "details": details,
        }
        print(f"[Compare {tool_key}] score={out[tool_key]['avg_rubric_score']}/25 latency={out[tool_key]['avg_latency_sec']}s")

    (RESULTS_DIR / "tool_comparison.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def run_matrix(tool_key: str = "qwen") -> dict:
    """Generate the full 10-paper Verified Literature Matrix."""
    papers = load_papers()
    rows, summaries = [], []
    for p in papers:
        res = run_one_paper(p, tool_key=tool_key, prompt_version="v5", check_apis=True)
        if res["matrix_row"]:
            rows.append(res["matrix_row"])
        if res["summary"]:
            summaries.append(res["summary"].model_dump())
        print(f"[Matrix {p['paper_id']}] status={res['matrix_row']['human_review_status'] if res['matrix_row'] else 'FAILED'}")
        _pace_after_call(res["llm"])

    out = {"tool": tool_key, "model": TOOL_PROFILES[tool_key]["model"], "total_papers": len(papers), "rows": rows, "summaries": summaries}
    (RESULTS_DIR / "literature_matrix.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ThesisTrail Case Study experiments.")
    parser.add_argument("--audit", action="store_true", help="Run 32-case Citation Audit benchmark (no LLM key needed).")
    parser.add_argument("--prompts", action="store_true", help="Run v1-v5 prompt experiment.")
    parser.add_argument("--reliability", action="store_true", help="Run 10-run consistency test on v5.")
    parser.add_argument("--compare", action="store_true", help="Compare Qwen 3.8 27B vs GPT-OSS 120B.")
    parser.add_argument("--matrix", action="store_true", help="Generate 10-paper Literature Matrix.")
    parser.add_argument("--all", action="store_true", help="Run ALL experiments (requires GROQ_API_KEY in .env).")
    parser.add_argument("--provider", default="qwen", choices=["qwen", "gpt_oss"])
    args = parser.parse_args()

    if args.all:
        if not has_key("qwen"):
            raise SystemExit("ERROR: --all requires GROQ_API_KEY in .env")
        run_audit_benchmark()
        run_prompt_experiment(args.provider)
        run_reliability_test(args.provider)
        run_tool_comparison()
        run_matrix(args.provider)
        return

    if args.audit or not any([args.prompts, args.reliability, args.compare, args.matrix]):
        run_audit_benchmark()
    if args.prompts:
        run_prompt_experiment(args.provider)
    if args.reliability:
        run_reliability_test(args.provider)
    if args.compare:
        run_tool_comparison()
    if args.matrix:
        run_matrix(args.provider)


if __name__ == "__main__":
    main()
