from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import os
import re
from urllib.parse import urlparse

from ddgs import DDGS
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import send_update_record


FIELD_MAP = {
    "website": "fUDmDn",
}

FIELD_TYPES = {
    "website": "url",
}


BLOCKED_DOMAINS = {
    "fda.gov",
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "wikipedia.org",

    "bizprofile.net",
    "redica.com",
    "503bpharmacynearme.com",
    "industrynet.com",
    "healthgrades.com",
    "thepeptidelist.com",
    "findmychemist.com",
    "batchguild.com",

    "flcompany.info",
    "veritura.co",
    "bizapedia.com",
    "datanyze.com",
    "buzzfile.com",
    "nationalprovider.org",
    "factoryregistry.com",
    "pharmacygps.com",
    "allbiz.com",
}

def clean_domain(url):
    if not url:
        return None

    try:
        parsed = urlparse(url)
        domain = parsed.netloc.lower()

        if domain.startswith("www."):
            domain = domain[4:]

        return domain or None
    except Exception:
        return None


def is_blocked_domain(domain):
    if not domain:
        return True

    for blocked in BLOCKED_DOMAINS:
        if domain == blocked or domain.endswith("." + blocked):
            return True

    return False


def normalize_company_words(name):
    name = name.lower()

    # Remove common legal suffixes only for candidate scoring,
    # NOT for customer deduplication.
    name = re.sub(
        r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|company|co)\b",
        " ",
        name,
    )

    name = re.sub(r"[^a-z0-9]+", " ", name)

    return {
        word
        for word in name.split()
        if len(word) >= 3
    }

def score_candidate(company_name, result):
    url = result.get("href") or result.get("url")
    title = (result.get("title") or "").lower()
    body = (result.get("body") or "").lower()

    domain = clean_domain(url)

    if not domain or is_blocked_domain(domain):
        return -100

    company_words = normalize_company_words(company_name)

    domain_core = domain.split(".")[0]
    domain_core = re.sub(r"[^a-z0-9]", "", domain_core)

    compact_company = re.sub(
        r"[^a-z0-9]",
        "",
        " ".join(company_words),
    )

    score = 0

    # Strongest signal: company name resembles the domain
    if compact_company and compact_company in domain_core:
        score += 10
    elif domain_core and domain_core in compact_company:
        score += 8

    # Word overlap in domain
    for word in company_words:
        if word in domain_core:
            score += 4

    # Supporting signals only
    for word in company_words:
        if word in title:
            score += 1
        if word in body:
            score += 0.5

    try:
        path = urlparse(url).path.strip("/")
        if not path:
            score += 2
    except Exception:
        pass

    return score


def find_official_website(company_name, city=None, state=None):
    location = ", ".join(
        x for x in [city, state] if x
    )

    query = f'"{company_name}" {location} official website'

    try:
        results = list(
            DDGS().text(
                query,
                max_results=8,
            )
        )
    except Exception as exc:
        print(
            f"  Search warning: "
            f"{type(exc).__name__}: {exc}"
        )
        return None, [], "SEARCH_FAILED"

    candidates = []

    for result in results:
        url = result.get("href") or result.get("url")

        if not url:
            continue

        score = score_candidate(
            company_name,
            result,
        )

        if score < 0:
            continue

        candidates.append({
            "url": url,
            "domain": clean_domain(url),
            "score": score,
            "title": result.get("title"),
        })

    candidates.sort(
        key=lambda x: x["score"],
        reverse=True,
    )

    if not candidates:
        return None, candidates, "NO_MATCH"

    best = candidates[0]

    if best["score"] < 8:
        return None, candidates, "LOW_CONFIDENCE"

    # 如果Top 2同分，不自动选择
    if len(candidates) > 1:
        second = candidates[1]

        if second["score"] == best["score"]:
            return None, candidates, "AMBIGUOUS"

    root_url = f"https://{best['domain']}"

    return root_url, candidates, "AUTO_ACCEPT"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    load_dotenv(".env")

    webhook = os.getenv(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
    )

    if args.apply and not webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                    l.id,
                    l.screening_id,
                    l.company_name,
                    l.company_website,
                    l.wecom_record_id,
                    f.city,
                    f.state
                FROM lead_screening_results l
                LEFT JOIN fda_503b_facilities f
                  ON f.ai_lead_record_id = l.wecom_record_id
                WHERE
                    l.company_website IS NULL
                    AND l.wecom_record_id IS NOT NULL
                    AND l.source = 'FDA 503B'
                ORDER BY l.id
                LIMIT %s
                """,
                (args.limit,),
            )

            rows = cur.fetchall()

        print(f"Customers to inspect: {len(rows)}")
        print(
            f"Mode: {'APPLY' if args.apply else 'DRY RUN'}"
        )
        print()

        for row in rows:
            print(
                f"{row['screening_id']} | "
                f"{row['company_name']}"
            )

            website, candidates, decision = find_official_website(
                row["company_name"],
                row["city"],
                row["state"],
            )

            print("  Top candidates:")

            for candidate in candidates[:3]:
                print(
                    f"    score={candidate['score']} "
                    f"{candidate['domain']} | "
                    f"{candidate['title']}"
                )

            print(f"  Decision: {decision}")

            if not website:
                print("  RESULT: REVIEW REQUIRED")
                print()
                continue

            print(f"  RESULT: {website}")

            if not args.apply:
                print()
                continue

            values = build_wecom_values(
                {"website": website},
                FIELD_MAP,
                FIELD_TYPES,
            )

            send_update_record(
                webhook,
                row["wecom_record_id"],
                values,
            )

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE lead_screening_results
                    SET
                        company_website = %s,
                        updated_at = now()
                    WHERE id = %s
                    AND company_website IS NULL
                    """,
                    (
                        website,
                        row["id"],
                    ),
                )

            conn.commit()

            print("  SUCCESS")
            print()            


if __name__ == "__main__":
    main()
