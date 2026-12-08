"""
Optional data-prep script used to download 10 open-access papers on student productivity
from Crossref (`data/papers/`).

Note: `data/papers/` and `data/audit_cases.json` are already saved in the repo.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import time
import requests

ROOT = Path(__file__).resolve().parent.parent
PAPERS_DIR = ROOT / "data" / "papers"
HEADERS = {"User-Agent": "ThesisTrail-CaseStudy/0.1 (mailto:2025.kartikw@isu.ac.in)"}


def strip_tags(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw or "")).strip()


def fetch_papers(target: int = 10) -> list[dict]:
    queries = [
        "student productivity academic performance time management",
        "university students study habits procrastination academic performance",
        "student learning productivity digital tools higher education",
    ]
    papers, seen = [], set()
    for q in queries:
        if len(papers) >= target:
            break
        r = requests.get(
            "https://api.crossref.org/works",
            params={"query.bibliographic": q, "filter": "has-abstract:true,has-references:true,has-license:true,from-pub-date:2018-01-01,type:journal-article", "rows": 35},
            headers=HEADERS,
            timeout=30,
        )
        r.raise_for_status()
        for item in r.json().get("message", {}).get("items", []):
            if len(papers) >= target:
                break
            title = strip_tags((item.get("title") or [""])[0]).rstrip(".")
            abstract = strip_tags(item.get("abstract") or "")
            if len(title) < 20 or len(abstract) < 300 or title.lower() in seen:
                continue
            text_l = f"{title} {abstract}".lower()
            if not any(w in text_l for w in ("student", "undergraduate", "college", "university")):
                continue
            if not any(w in text_l for w in ("productivity", "time management", "study habit", "procrastination", "academic performance")):
                continue
            lic = next((l.get("URL", "") for l in item.get("license", []) if "creativecommons.org" in l.get("URL", "").lower()), "")
            if not lic:
                continue
            authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in item.get("author", []) if a.get("family")][:6]
            refs = [
                {"title": (ref.get("article-title") or ref.get("volume-title") or "").strip().rstrip("."), "authors": [ref["author"]] if ref.get("author") else [], "year": int(str(ref["year"])[:4]) if str(ref.get("year", ""))[:4].isdigit() else None, "doi": ref.get("DOI"), "venue": ref.get("journal-title")}
                for ref in item.get("reference", [])
                if len((ref.get("article-title") or ref.get("volume-title") or "").strip()) >= 12
            ][:5]
            if not authors or len(refs) < 2:
                continue
            dates = (item.get("published-print") or item.get("published-online") or item.get("created") or {}).get("date-parts", [[2022]])
            year = int(dates[0][0]) if dates and dates[0] and dates[0][0] else 2022
            doi = (item.get("DOI") or "").strip() or None
            venue = strip_tags((item.get("container-title") or ["Open Access Journal"])[0])
            lic_label = "CC-BY-NC" if "by-nc" in lic.lower() else "CC-BY"
            pid = f"P{len(papers) + 1:02d}"
            seen.add(title.lower())
            papers.append({
                "paper_id": pid, "title": title, "authors": authors, "year": year, "venue": venue, "doi": doi,
                "url": item.get("URL") or (f"https://doi.org/{doi}" if doi else ""), "license": lic_label, "abstract": abstract,
                "full_text": f"Title: {title}\nAuthors: {', '.join(authors)} ({year})\nVenue: {venue} | License: {lic_label}\n\nAbstract:\n{abstract}",
                "references": refs,
            })
            time.sleep(0.2)
    return papers


def main() -> None:
    PAPERS_DIR.mkdir(parents=True, exist_ok=True)
    papers = fetch_papers(10)
    for p in papers:
        (PAPERS_DIR / f"{p['paper_id']}.json").write_text(json.dumps(p, indent=2), encoding="utf-8")
    (PAPERS_DIR / "all_papers.json").write_text(json.dumps(papers, indent=2), encoding="utf-8")
    print(f"Saved {len(papers)} papers.")


if __name__ == "__main__":
    main()
