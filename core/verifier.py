"""
Citation & Quote Verification Engine for ThesisTrail (Stage 3).

Checks claims and citations using deterministic Python + public academic APIs
instead of letting an LLM guess:
  1. Verifies whether each evidence quote appears verbatim in the source paper.
  2. Queries Crossref (and EuropePMC as fallback) to check title, authors, and year.
  3. Labels every citation as: Correct, Partly correct, Wrong, or Unverifiable.
  4. Builds a Google Scholar link for quick human spot-checking.
"""

from __future__ import annotations

from difflib import SequenceMatcher
import re
from urllib.parse import quote_plus
import requests

CROSSREF_URL = "https://api.crossref.org/works"
EUROPEPMC_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
HEADERS = {"User-Agent": "ThesisTrail-CaseStudy/0.1 (mailto:2025.kartikw@isu.ac.in)"}


def clean_text(text: str) -> str:
    """Normalize smart quotes, dashes, case, and extra whitespace."""
    for old, new in [("“", '"'), ("”", '"'), ("‘", "'"), ("’", "'"), ("–", "-"), ("—", "-")]:
        text = text.replace(old, new)
    return re.sub(r"\s+", " ", text.lower()).strip()


def quote_exists_in_text(quote: str, source_text: str) -> bool:
    """Return True if `quote` matches verbatim (ignoring quote style/spacing/punctuation)."""
    if not quote or len(quote.strip()) < 8:
        return False
    norm_q = clean_text(quote).strip("\"' .,;:")
    norm_src = clean_text(source_text)
    if norm_q in norm_src:
        return True
    alnum_q = re.sub(r"[^a-z0-9 ]+", "", norm_q)
    alnum_src = re.sub(r"[^a-z0-9 ]+", "", norm_src)
    return len(alnum_q) >= 12 and alnum_q in alnum_src


def title_match_score(a: str, b: str) -> float:
    """Return similarity between 0.0 and 1.0 for two paper titles."""
    na = re.sub(r"[^a-z0-9 ]+", "", clean_text(a))
    nb = re.sub(r"[^a-z0-9 ]+", "", clean_text(b))
    return SequenceMatcher(None, na, nb).ratio() if (na and nb) else 0.0


def authors_match(cited_authors: list[str], actual_authors: list[str]) -> bool:
    """Return True if at least one cited surname matches the published author list."""
    def surnames(names: list[str]) -> set[str]:
        found: set[str] = set()
        for name in names:
            tokens = [t for t in re.sub(r"[^a-zA-Z\s-]", " ", name).lower().split() if len(t) > 1]
            if tokens:
                found.update([tokens[0], tokens[-1]])  # Handles 'First Last' and 'Last F'
        return found

    return bool(cited_authors and actual_authors and (surnames(cited_authors) & surnames(actual_authors)))


def is_too_vague(title: str, authors: list[str], year: int | None, doi: str | None) -> bool:
    """Return True if citation has too little metadata to verify fairly."""
    words = [w for w in re.findall(r"[a-zA-Z0-9]+", title) if len(w) > 2]
    no_author = not authors or all(a.strip().lower() in {"", "unknown", "anonymous", "n/a"} for a in authors)
    return (len(words) <= 3 and not doi and year is None) or (no_author and year is None and not doi and len(words) <= 4)


def scholar_link(title: str, authors: list[str]) -> str:
    """Build a one-click Google Scholar search URL."""
    query = f'"{title}"' + (f" {authors[0]}" if authors else "")
    return f"https://scholar.google.com/scholar?q={quote_plus(query)}"


def search_crossref(title: str, doi: str | None = None) -> tuple[dict | None, bool]:
    """Look up a paper in Crossref by DOI or title (with 1 retry on timeout)."""
    reachable = False
    for attempt in range(2):
        try:
            if doi:
                clean_doi = doi.replace("https://doi.org/", "").strip()
                r = requests.get(f"{CROSSREF_URL}/{clean_doi}", headers=HEADERS, timeout=15)
                reachable = True
                if r.status_code == 200:
                    item = r.json().get("message", {})
                    found_title = re.sub(r"<[^>]+>", " ", (item.get("title") or [""])[0])
                    if title_match_score(title, found_title) >= 0.72:
                        return _parse_crossref(item), True

            r = requests.get(CROSSREF_URL, params={"query.title": title, "rows": 3}, headers=HEADERS, timeout=15)
            reachable = True
            if r.status_code == 200:
                for item in r.json().get("message", {}).get("items", []):
                    found_title = re.sub(r"<[^>]+>", " ", (item.get("title") or [""])[0])
                    if title_match_score(title, found_title) >= 0.80:
                        return _parse_crossref(item), True
            return None, reachable
        except requests.RequestException:
            if attempt == 1:
                return None, reachable
    return None, reachable


def _parse_crossref(item: dict) -> dict:
    authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get("author", []) if a.get("family")]
    dates = (item.get("published-print") or item.get("published-online") or item.get("created") or {}).get("date-parts", [[None]])
    year = dates[0][0] if dates and dates[0] else None
    doi = item.get("DOI")
    return {
        "source": "Crossref",
        "title": (item.get("title") or [""])[0],
        "authors": authors,
        "year": year,
        "url": f"https://doi.org/{doi}" if doi else item.get("URL"),
    }


def search_europepmc(title: str) -> tuple[dict | None, bool]:
    """Fallback lookup in EuropePMC."""
    try:
        r = requests.get(
            EUROPEPMC_URL,
            params={"query": f'TITLE:"{title}"', "format": "json", "resultType": "lite", "pageSize": 3},
            headers=HEADERS,
            timeout=8,
        )
        if r.status_code != 200:
            return None, True
        for item in r.json().get("resultList", {}).get("result", []):
            found_title = (item.get("title") or "").rstrip(".")
            if title_match_score(title, found_title) >= 0.80:
                authors = [a.strip() for a in (item.get("authorString") or "").split(",") if a.strip()][:6]
                yr = item.get("pubYear")
                year = int(yr) if yr and str(yr).isdigit() else None
                pmcid, doi = item.get("pmcid"), item.get("doi")
                url = f"https://europepmc.org/article/PMC/{pmcid}" if pmcid else (f"https://doi.org/{doi}" if doi else None)
                return {"source": "EuropePMC", "title": found_title, "authors": authors, "year": year, "url": url}, True
    except requests.RequestException:
        return None, False
    return None, True


def audit_citation(case: dict, paper_texts: dict[str, str] | None = None) -> dict:
    """Audit one citation case and return a verdict dict."""
    title = case["cited_title"]
    authors = case.get("cited_authors", [])
    year = case.get("cited_year")
    doi = case.get("cited_doi")
    quote = case.get("claimed_quote", "")
    g_url = scholar_link(title, authors)

    def make_result(verdict: str, reason: str, source: str, exists: bool, auth_ok: bool, yr_ok: bool | None, q_ok: bool | None, match: dict | None = None) -> dict:
        return {
            "case_id": case["case_id"],
            "cited_title": title,
            "cited_authors": authors,
            "cited_year": year,
            "exists_in_registry": exists,
            "authors_match": auth_ok,
            "year_match": yr_ok,
            "quote_found_in_source": q_ok,
            "verdict": verdict,
            "reason": reason,
            "registry_source": source,
            "matched_title": match["title"] if match else None,
            "matched_authors": match["authors"][:5] if match else [],
            "matched_url": match["url"] if match else None,
            "google_scholar_url": g_url,
        }

    # Gate 1: Reject overly vague citations instead of calling them Wrong
    if is_too_vague(title, authors, year, doi):
        return make_result(
            "Unverifiable",
            "Insufficient bibliographic metadata (missing specific title, author, year, and DOI).",
            "Metadata Gate",
            False, False, None, None,
        )

    # Gate 2: Look up in Crossref, then EuropePMC
    match, crossref_ok = search_crossref(title, doi=doi)
    epmc_ok = True
    if not match:
        match, epmc_ok = search_europepmc(title)

    if not match and not (crossref_ok or epmc_ok):
        return make_result("Unverifiable", "Crossref and EuropePMC are unreachable right now.", "Network Unavailable", False, False, None, None)

    if not match:
        return make_result(
            "Wrong",
            "No matching publication found in Crossref or EuropePMC (likely fabricated/non-existent).",
            "Crossref + EuropePMC",
            False, False, False, False if quote else None,
        )

    # Gate 3: Compare authors, year (±1 yr tolerance for online vs print), and claimed quote
    auth_ok = authors_match(authors, match["authors"])
    yr_ok = True if (year is None or match["year"] is None) else (abs(int(year) - int(match["year"])) <= 1)

    q_ok: bool | None = None
    if quote and paper_texts:
        src = paper_texts.get(case.get("source_paper_id", ""), "")
        q_ok = quote_exists_in_text(quote, src) if src else None

    issues = []
    if not auth_ok:
        issues.append(f"Author mismatch (cited: {authors}, actual: {match['authors'][:3]})")
    if not yr_ok:
        issues.append(f"Year mismatch (cited: {year}, actual: {match['year']})")
    if q_ok is False:
        issues.append("Claimed quote NOT found verbatim in source paper")

    if not issues:
        msg = f"Verified in {match['source']}: title, authors, year" + (", and verbatim quote match." if q_ok else " match.")
        return make_result("Correct", msg, match["source"], True, True, True, q_ok, match)

    msg = f"Paper exists in {match['source']}, but: " + "; ".join(issues) + "."
    return make_result("Partly correct", msg, match["source"], True, auth_ok, yr_ok, q_ok, match)
