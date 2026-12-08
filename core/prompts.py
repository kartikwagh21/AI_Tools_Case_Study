"""
Prompt Library for ThesisTrail (Case Study 100, Variant E).

Contains:
1. Five prompt iterations (v1 -> v5) to test:
   "Does refining the prompt five times improve review quality?"
2. All 6 building blocks (Role, Context, Task, Constraints, Examples, Format)
   with reusable [PLACEHOLDERS] and negative constraints.
3. A reusable 6-block Citation Audit prompt template.
"""

from __future__ import annotations

# Each version is a plain Python dictionary so it is easy to read and edit live.
PROMPTS: dict[str, dict[str, str]] = {
    "v1": {
        "name": "v1 - Baseline (Role + Task only)",
        "change": "Starting baseline: plain text summary with no JSON format, constraints, or examples.",
        "role": "You are a helpful academic research assistant.",
        "context": "",
        "task": (
            "Summarize the paper '[PAPER_TITLE]' by [PAPER_AUTHORS] ([PAPER_YEAR]). "
            "Include its research question, method, key findings with quotes, and references.\n\n"
            "Paper Text:\n[PAPER_TEXT]"
        ),
        "constraints": "",
        "examples": "",
        "format": "",
    },
    "v2": {
        "name": "v2 - Added JSON Output Format + [PLACEHOLDERS]",
        "change": "Changed 1 thing: added a strict JSON output schema and reusable [PLACEHOLDERS].",
        "role": "You are an academic literature review assistant at ThesisTrail.",
        "context": "",
        "task": (
            "Analyze paper [PAPER_ID]: '[PAPER_TITLE]' by [PAPER_AUTHORS] ([PAPER_YEAR]). "
            "Extract the research question, methodology, up to [MAX_FINDINGS] findings with quotes, "
            "limitations, citations mentioned, and a takeaway.\n\n"
            "Paper Text:\n[PAPER_TEXT]\n\nKnown References:\n[REFERENCE_LIST]"
        ),
        "constraints": "",
        "examples": "",
        "format": (
            "Return ONLY valid JSON with these exact keys:\n"
            '{"paper_id": "[PAPER_ID]", "research_question": "...", "methodology": "...", '
            '"key_findings": [{"claim": "...", "evidence_quote": "...", "section_hint": "..."}], '
            '"limitations": "...", "citations_mentioned": [{"title": "...", "authors": ["..."], "year": 2023}], '
            '"paraphrased_takeaway": "..."}'
        ),
    },
    "v3": {
        "name": "v3 - Added Negative Constraints",
        "change": "Changed 1 thing: added strict rules + negative constraints against guessing quotes or citations.",
        "role": "You are a strict academic literature analyst and citation auditor at ThesisTrail.",
        "context": "",
        "task": (
            "Analyze paper [PAPER_ID]: '[PAPER_TITLE]' by [PAPER_AUTHORS] ([PAPER_YEAR]).\n\n"
            "Paper Text:\n[PAPER_TEXT]\n\nKnown References:\n[REFERENCE_LIST]"
        ),
        "constraints": (
            "1. Every evidence_quote MUST be copied word-for-word from the Paper Text provided above.\n"
            "2. Write claim and paraphrased_takeaway in your own words (do not copy full paragraphs).\n"
            "3. NEGATIVE CONSTRAINT: NEVER invent citations, authors, years, numbers, or quotes not in the Paper Text or Known References.\n"
            "4. NEGATIVE CONSTRAINT: Do NOT add markdown fences or extra text outside the JSON.\n"
            "5. If limitations are missing, write 'Not explicitly stated in provided excerpt.'"
        ),
        "examples": "",
        "format": "",  # Filled from v2 below
    },
    "v4": {
        "name": "v4 - Added Context + Few-Shot Examples",
        "change": "Changed 1 thing: added ThesisTrail Chandigarh context and a good vs. bad example.",
        "role": "You are a strict academic literature analyst and citation auditor at ThesisTrail.",
        "context": (
            "ThesisTrail (Chandigarh) prepares verified literature reviews from open-access papers. "
            "Earlier AI drafts invented claims and fake references. Your JSON feeds an automated quote & citation checker."
        ),
        "task": (
            "Analyze paper [PAPER_ID]: '[PAPER_TITLE]' by [PAPER_AUTHORS] ([PAPER_YEAR]).\n\n"
            "Paper Text:\n[PAPER_TEXT]\n\nKnown References:\n[REFERENCE_LIST]"
        ),
        "constraints": "",  # Filled from v3 below
        "examples": (
            "VALID finding example:\n"
            '{"claim": "Weekly time-blocking improved homework completion.", '
            '"evidence_quote": "structured weekly time-blocking increased assignment completion rates by 22%", '
            '"section_hint": "Results"}\n\n'
            "FORBIDDEN:\n"
            "- Inventing a quote or citation not found in the Paper Text.\n"
            "- Copying the abstract word-for-word into paraphrased_takeaway."
        ),
        "format": "",  # Filled from v2 below
    },
    "v5": {
        "name": "v5 - Production 6-Block Prompt (Exact Span Policy)",
        "change": "Changed 1 thing: added exact character-span policy (10-30 words, no '...') and license tracking.",
        "role": "You are ThesisTrail's Senior Research Evidence Extractor. Factual accuracy matters more than style.",
        "context": (
            "ThesisTrail (Chandigarh) builds verified literature matrices from open-access papers on student productivity. "
            "Paper [PAPER_ID] uses license [PAPER_LICENSE]. Every quote is checked character-by-character against the Paper Text, "
            "and every citation is checked in Crossref/EuropePMC."
        ),
        "task": (
            "Extract a verified JSON summary for [PAPER_ID] ('[PAPER_TITLE]', [PAPER_AUTHORS], [PAPER_YEAR]).\n"
            "Include:\n"
            "- research_question: 1 paraphrased sentence.\n"
            "- methodology: 1-2 paraphrased sentences.\n"
            "- key_findings: 2 to [MAX_FINDINGS] findings, each with an exact 10-30 word evidence_quote from the Paper Text below.\n"
            "- limitations: stated limitations or 'Not explicitly stated in provided excerpt.'\n"
            "- citations_mentioned: up to 5 references explicitly present in the Paper Text or Known References below.\n"
            "- paraphrased_takeaway: 2-sentence takeaway in your own words.\n\n"
            "Paper Text:\n[PAPER_TEXT]\n\nKnown References:\n[REFERENCE_LIST]"
        ),
        "constraints": (
            "1. VERBATIM QUOTE RULE: Copy evidence_quote character-for-character from the Paper Text. Never use ellipses (...).\n"
            "2. PARAPHRASE RULE: Paraphrase research_question, methodology, claim, and paraphrased_takeaway.\n"
            "3. NEGATIVE CONSTRAINT: NEVER invent titles, authors, years, DOIs, sample sizes, or percentages.\n"
            "4. NEGATIVE CONSTRAINT: NEVER use external papers from memory; only cite references in the Paper Text or Known References.\n"
            "5. NEGATIVE CONSTRAINT: Output ONLY a single raw JSON object."
        ),
        "examples": "",  # Filled from v4 below
        "format": (
            "Output ONLY raw JSON matching:\n"
            "{\n"
            '  "paper_id": "[PAPER_ID]",\n'
            '  "research_question": "string",\n'
            '  "methodology": "string",\n'
            '  "key_findings": [\n'
            '    {"claim": "string", "evidence_quote": "exact substring from the Paper Text", "section_hint": "Abstract|Introduction|Methods|Results|Discussion"}\n'
            "  ],\n"
            '  "limitations": "string",\n'
            '  "citations_mentioned": [{"title": "string", "authors": ["First Last"], "year": 2022}],\n'
            '  "paraphrased_takeaway": "string"\n'
            "}"
        ),
    },
}

# Reuse shared blocks cleanly without duplicating long strings
PROMPTS["v3"]["format"] = PROMPTS["v2"]["format"]
PROMPTS["v4"]["constraints"] = PROMPTS["v3"]["constraints"]
PROMPTS["v4"]["format"] = PROMPTS["v2"]["format"]
PROMPTS["v5"]["examples"] = PROMPTS["v4"]["examples"]


CITATION_AUDIT_TEMPLATE = {
    "role": "You are a strict academic citation auditor at ThesisTrail.",
    "context": "ThesisTrail verifies whether cited papers, authors, years, and quotes are real before publishing.",
    "task": (
        "Check this citation against the provided evidence:\n"
        "- Cited Title: [CITED_TITLE]\n"
        "- Cited Authors: [CITED_AUTHORS]\n"
        "- Cited Year: [CITED_YEAR]\n"
        "- Claimed Quote: [CLAIMED_QUOTE]\n"
        "- Source Text:\n[SOURCE_TEXT]"
    ),
    "constraints": (
        "1. Mark 'Correct' only if title, authors, year, and quote all match.\n"
        "2. Mark 'Partly correct' if the paper is real but author, year, or quote is wrong.\n"
        "3. Mark 'Wrong' if the paper does not exist.\n"
        "4. Mark 'Unverifiable' if metadata is too vague.\n"
        "5. NEGATIVE CONSTRAINT: NEVER guess missing DOIs, years, or authors from memory."
    ),
    "examples": (
        'Input: Title="Study on Productivity", Authors=[], Year=None\n'
        'Output: {"verdict": "Unverifiable", "reason": "Too vague: missing authors and year."}'
    ),
    "format": '{"verdict": "Correct|Partly correct|Wrong|Unverifiable", "reason": "short explanation"}',
}


def _join_blocks(template: dict[str, str]) -> str:
    """Format non-empty building blocks into one clear prompt string."""
    labels = [
        ("role", "ROLE"),
        ("context", "CONTEXT"),
        ("task", "TASK"),
        ("constraints", "CONSTRAINTS"),
        ("examples", "EXAMPLES"),
        ("format", "OUTPUT FORMAT"),
    ]
    parts = [f"### {title}\n{template[key]}" for key, title in labels if template.get(key)]
    return "\n\n".join(parts)


def build_prompt(version: str, paper: dict) -> str:
    """Fill [PLACEHOLDERS] in a summary prompt template (`v1`..`v5`) with paper data."""
    if version not in PROMPTS:
        raise ValueError(f"Unknown version '{version}'. Choose from {list(PROMPTS)}.")

    refs = paper.get("references", [])[:10]
    refs_text = "\n".join(
        f"- {r['title']} ({', '.join(r.get('authors', [])[:3])}, {r.get('year') or 'n.d.'})"
        for r in refs
    ) or "None listed."

    text = _join_blocks(PROMPTS[version])
    replacements = {
        "[PAPER_ID]": paper["paper_id"],
        "[PAPER_TITLE]": paper["title"],
        "[PAPER_AUTHORS]": ", ".join(paper["authors"]),
        "[PAPER_YEAR]": str(paper["year"]),
        "[PAPER_LICENSE]": paper.get("license", "CC-BY"),
        "[PAPER_TEXT]": paper["full_text"],
        "[REFERENCE_LIST]": refs_text,
        "[MAX_FINDINGS]": "3",
    }
    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)
    return text


def build_citation_audit_prompt(
    cited_title: str,
    cited_authors: list[str],
    cited_year: int | None,
    claimed_quote: str,
    source_text: str,
) -> str:
    """Fill [PLACEHOLDERS] in the reusable 6-block citation audit prompt."""
    text = _join_blocks(CITATION_AUDIT_TEMPLATE)
    replacements = {
        "[CITED_TITLE]": cited_title,
        "[CITED_AUTHORS]": ", ".join(cited_authors) or "None",
        "[CITED_YEAR]": str(cited_year) if cited_year else "None",
        "[CLAIMED_QUOTE]": claimed_quote or "None",
        "[SOURCE_TEXT]": source_text or "None provided",
    }
    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)
    return text
