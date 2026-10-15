from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import os
import re
import time
from urllib.parse import urlparse

from app.search.aliyun import AliyunWebSearch, SearchNotConfigured
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.sync_engine import build_wecom_values
from app.wecom_client import send_update_record


# ============================================================
# Configuration
# ============================================================

ROLE_QUERIES = [
    ("procurement", 100),
    ("purchasing", 100),
    ("strategic sourcing", 95),
    ("sourcing", 95),
    ("supply chain", 90),
    ("commercial operations", 75),
    ("business development", 70),
    ("operations", 60),
    ("president", 50),
    ("ceo", 50),
]


ROLE_DISPLAY = {
    "procurement": "Procurement",
    "purchasing": "Purchasing",
    "strategic sourcing": "Strategic Sourcing",
    "sourcing": "Sourcing",
    "supply chain": "Supply Chain",
    "commercial operations": "Commercial Operations",
    "business development": "Business Development",
    "operations": "Operations",
    "president": "President",
    "ceo": "CEO",
}


BLOCKED_DOMAINS = {
    "zoominfo.com",
    "rocketreach.co",
    "signalhire.com",
    "contactout.com",
    "peopleai.com",
    "theorg.com",
    "crunchbase.com",
    "pitchbook.com",
    "bing.com",
    "sec.gov",
    "govinfo.gov",
    "incfact.com",
    "ziprecruiter.com",
    "indeed.com",
    "slprovence.com",
}


# AI客户线索筛选 WeCom fields
FIELD_MAP = {
    "contact_name": "fMzwKj",
    "contact_email": "fIqpFX",
    "contact_phone": "fFsimI",
    "linkedin_url": "f2vwKK",

    "contact_title": "fP4mcb",
    "contact_source": "fmjJIQ",
    "contact_score": "fSqF6D",
}


FIELD_TYPES = {
    "contact_name": "text",
    "contact_email": "email",
    "contact_phone": "phone",
    "linkedin_url": "url",

    "contact_title": "text",
    "contact_source": "single_select",
    "contact_score": "number",
}


# ============================================================
# Basic helpers
# ============================================================

def clean_text(value):
    return " ".join((value or "").split())


def domain_of(url):
    if not url:
        return ""

    try:
        domain = urlparse(url).netloc.lower()

        if domain.startswith("www."):
            domain = domain[4:]

        return domain

    except Exception:
        return ""


def normalize_words(text):
    text = (text or "").lower()

    text = re.sub(
        r"\b("
        r"inc|incorporated|llc|ltd|limited|"
        r"corp|corporation|company|co"
        r")\b",
        " ",
        text,
    )

    text = re.sub(
        r"[^a-z0-9]+",
        " ",
        text,
    )

    # These words are too generic to identify a company
    stop_words = {
        "503b",
        "503a",
        "outsourcing",
        "facility",
        "pharmacy",
        "pharmaceutical",
        "pharmaceuticals",
        "compounding",
        "services",
        "health",
    }

    return {
        word
        for word in text.split()
        if len(word) >= 3
        and word not in stop_words
    }


# ============================================================
# Company validation
# ============================================================

def company_relevance(
    company_name,
    title,
    body,
    url,
):
    """
    General search-result relevance check.

    It does NOT mean the person is confirmed.
    It only checks that the result appears related to
    the target company.
    """

    company_words = normalize_words(
        company_name
    )

    if not company_words:
        return False

    combined = (
        f"{title} {body}"
    ).lower()

    domain = domain_of(url)

    domain_text = (
        domain
        .replace("-", " ")
        .replace(".", " ")
    )

    matches = {
        word
        for word in company_words
        if (
            word in combined
            or word in domain_text
        )
    }

    if len(company_words) == 1:
        return len(matches) >= 1

    return len(matches) >= 2


def linkedin_company_match(
    company_name,
    title,
):
    """
    Conservative LinkedIn validation.

    Do not accept generic 503B wording as evidence
    that a person belongs to the target company.
    """

    company_words = normalize_words(
        company_name
    )

    # Generic company names cannot be safely matched
    if len(company_words) < 2:
        return False

    title_lower = (
        title or ""
    ).lower()

    matched = {
        word
        for word in company_words
        if word in title_lower
    }

    return len(matched) >= 2


# ============================================================
# Person / role extraction
# ============================================================

def likely_name_from_title(title):
    """
    Extract likely person's name from search title.

    Examples:
        Dayo Akinbi - Founder & CEO at Annovex Pharma
        Tony Schwartz - President/CEO @ Apertus
    """

    title = clean_text(title)

    patterns = [
        r"^("
        r"[A-Z][A-Za-z.'’\-]+"
        r"(?:\s+[A-Z][A-Za-z.'’\-]+){1,3}"
        r")\s*[-|–—]",

        r"^("
        r"[A-Z][A-Za-z.'’\-]+"
        r"(?:\s+[A-Z][A-Za-z.'’\-]+){1,3}"
        r"),",
    ]

    for pattern in patterns:
        match = re.search(
            pattern,
            title,
        )

        if match:
            return match.group(1).strip()

    return None


def is_person_name(name):
    if not name:
        return False

    words = name.split()

    if len(words) < 2:
        return False

    if len(words) > 4:
        return False

    bad_words = {
        "annual",
        "revenue",
        "procurement",
        "discounts",
        "pharmaceutical",
        "pharmaceuticals",
        "pharmacy",
        "company",
        "corporation",
        "outsourcing",
        "facility",
        "health",
        "services",
        "compounding",
    }

    for word in words:
        clean = word.lower().strip(
            ".,()[]"
        )

        if clean in bad_words:
            return False

    return True


def role_score(text):
    """
    IMPORTANT:
    This should normally receive the search-result TITLE,
    not the entire snippet.

    Snippets can contain unrelated neighboring search results.
    """

    text = (
        text or ""
    ).lower()

    best_score = 0
    best_role = None

    for role, score in ROLE_QUERIES:

        if (
            role in text
            and score > best_score
        ):
            best_score = score
            best_role = role

    return (
        best_score,
        best_role,
    )


def extract_email(text):
    if not text:
        return None

    matches = re.findall(
        r"[A-Za-z0-9._%+-]+"
        r"@[A-Za-z0-9.-]+"
        r"\.[A-Za-z]{2,}",
        text,
    )

    if not matches:
        return None

    return (
        matches[0]
        .strip(".,;:()[]<>")
        .lower()
    )


# ============================================================
# Search
# ============================================================

def safe_search(
    search_client,
    query,
    max_results=8,
):
    """
    MVP search layer using existing Aliyun web search.

    Returns a normalized shape compatible with
    the enrichment code:
        title
        url
        body
    """

    for attempt in range(2):
        try:
            results = search_client.search(
                query,
                limit=max_results,
            )

            normalized = []

            for item in results:
                normalized.append({
                    "title": item.get("title") or "",
                    "url": item.get("url") or "",
                    "body": item.get("snippet") or "",
                    "source": item.get(
                        "source",
                        "aliyun_web_search",
                    ),
                })

            return normalized

        except Exception as exc:
            if attempt == 0:
                time.sleep(1.5)
            else:
                print(
                    "  Search warning: "
                    f"{type(exc).__name__}: {exc}"
                )

    return []


def find_candidates(
    search_client,
    company_name,
    website=None,
):
    company_domain = domain_of(
        website
    )

    queries = [
        (
            f'"{company_name}" '
            f'procurement purchasing sourcing '
            f'"supply chain"'
        ),
        (
            f'site:linkedin.com/in '
            f'"{company_name}" '
            f'procurement sourcing '
            f'"supply chain" operations'
        ),
        (
            f'"{company_name}" '
            f'"business development" '
            f'"commercial operations" '
            f'operations CEO president'
        ),
        (
            f'site:linkedin.com/in '
            f'"{company_name}" '
            f'"business development" '
            f'operations CEO president'
        ),
    ]

    if company_domain:

        queries.extend([
            f'site:{company_domain} leadership',
            f'site:{company_domain} team',
            f'site:{company_domain} executives',
            f'site:{company_domain} management',
            f'site:{company_domain} '
            f'"business development"',
            f'site:{company_domain} operations',
                    (
            f'site:{company_domain} '
            f'leadership team management '
            f'operations "business development"'
        ),
        (
            f'site:{company_domain} '
            f'procurement purchasing sourcing '
            f'"supply chain"'
        ),
        ])

    candidates = {}

    for query in queries:

        results = safe_search(
            search_client,
            query,
            max_results=8,
        )

        for result in results:
            url = result.get("url")

            if not url:
                continue

            title = clean_text(
                result.get("title")
            )

            body = clean_text(
                result.get("body")
            )

            domain = domain_of(url)

            if domain in BLOCKED_DOMAINS:
                continue

            if not company_relevance(
                company_name,
                title,
                body,
                url,
            ):
                continue

            # IMPORTANT:
            # Role is inferred from TITLE only.
            score, matched_role = (
                role_score(title)
            )

            # A result without a useful role is not
            # strong enough to replace an existing contact.
            if score == 0:
                continue

            name = likely_name_from_title(
                title
            )

            if not is_person_name(name):
                continue

            source_type = "搜索"

            # ------------------------------------------------
            # Official company site
            # ------------------------------------------------

            if (
                company_domain
                and (
                    domain == company_domain
                    or domain.endswith(
                        "." + company_domain
                    )
                )
            ):
                score += 30
                source_type = "公司官网"

            # ------------------------------------------------
            # LinkedIn
            # ------------------------------------------------

            elif "linkedin.com" in domain:

                # Only personal profiles
                if "/in/" not in url:
                    continue

                # Must clearly belong to target company
                if not linkedin_company_match(
                    company_name,
                    title,
                ):
                    continue

                score += 15
                source_type = "LinkedIn"

            # Other search results are allowed only
            # as supporting candidate sources.
            else:
                source_type = "搜索"

            email = extract_email(
                f"{title} {body}"
            )

            linkedin_url = (
                url
                if "linkedin.com" in domain
                and "/in/" in url
                else None
            )

            # Deduplicate same person/profile
            key = (
                name.lower(),
                linkedin_url or url,
            )

            candidate = {
                "name": name,
                "role": matched_role,
                "role_display": (
                    ROLE_DISPLAY.get(
                        matched_role,
                        matched_role,
                    )
                ),
                "email": email,
                "linkedin": linkedin_url,
                "source_type": source_type,
                "source_url": url,
                "score": score,
                "title": title,
            }

            old = candidates.get(key)

            if (
                old is None
                or candidate["score"]
                > old["score"]
            ):
                candidates[key] = (
                    candidate
                )

    result = list(
        candidates.values()
    )

    result.sort(
        key=lambda x: (
            x["score"],
            bool(x["email"]),
            bool(x["linkedin"]),
        ),
        reverse=True,
    )

    return result


# ============================================================
# Database
# ============================================================

def get_customers(
    conn,
    *,
    limit,
    source=None,
    all_sources=False,
):
    with conn.cursor(
        row_factory=dict_row
    ) as cur:

        if all_sources:

            cur.execute(
                """
                SELECT
                    id,
                    screening_id,
                    company_name,
                    source,
                    company_website,
                    contact_name,
                    contact_email,
                    contact_phone,
                    linkedin_url,
                    wecom_record_id
                FROM lead_screening_results
                WHERE
                    wecom_record_id IS NOT NULL
                ORDER BY id
                LIMIT %s
                """,
                (limit,),
            )

        else:

            cur.execute(
                """
                SELECT
                    id,
                    screening_id,
                    company_name,
                    source,
                    company_website,
                    contact_name,
                    contact_email,
                    contact_phone,
                    linkedin_url,
                    wecom_record_id
                FROM lead_screening_results
                WHERE
                    wecom_record_id IS NOT NULL
                    AND source = %s
                ORDER BY id
                LIMIT %s
                """,
                (
                    source,
                    limit,
                ),
            )

        return cur.fetchall()


# ============================================================
# Apply
# ============================================================

def apply_candidate(
    conn,
    *,
    row,
    candidate,
    webhook,
):
    """
    MVP rule:

    - Only candidates >= 60
    - Only Company Website or LinkedIn
    - Do not replace phone unless a new phone
      has actually been discovered.
    - Do not erase existing email/phone.
    """

    if candidate["score"] < 60:
        return False

    if candidate["source_type"] not in {
        "公司官网",
        "LinkedIn",
    }:
        return False

    data = {
        "contact_name": (
            candidate["name"]
        ),
        "contact_title": (
            candidate["role_display"]
        ),
        "contact_source": (
            candidate["source_type"]
        ),
        "contact_score": (
            candidate["score"]
        ),
    }

    if candidate.get("email"):
        data["contact_email"] = (
            candidate["email"]
        )

    if candidate.get("linkedin"):
        data["linkedin_url"] = (
            candidate["linkedin"]
        )

    values = build_wecom_values(
        data,
        {
            key: FIELD_MAP[key]
            for key in data
        },
        {
            key: FIELD_TYPES[key]
            for key in data
        },
    )

    # First WeCom
    send_update_record(
        webhook,
        row["wecom_record_id"],
        values,
    )

    # Then PostgreSQL
    sets = [
        "contact_name = %s",
        "updated_at = now()",
    ]

    params = [
        candidate["name"],
    ]

    if candidate.get("email"):
        sets.append(
            "contact_email = %s"
        )
        params.append(
            candidate["email"]
        )

    if candidate.get("linkedin"):
        sets.append(
            "linkedin_url = %s"
        )
        params.append(
            candidate["linkedin"]
        )

    # Store source evidence in PostgreSQL
    sets.append(
        "contact_source_url = %s"
    )

    params.append(
        candidate["source_url"]
    )

    params.append(
        row["id"]
    )

    with conn.cursor() as cur:

        cur.execute(
            f"""
            UPDATE lead_screening_results
            SET {", ".join(sets)}
            WHERE id = %s
            """,
            params,
        )

    conn.commit()

    return True


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=5,
    )

    parser.add_argument(
        "--apply",
        action="store_true",
    )

    parser.add_argument(
        "--source",
        default="FDA 503B",
        help=(
            "Customer source to process. "
            "Default: FDA 503B"
        ),
    )

    parser.add_argument(
        "--all-sources",
        action="store_true",
        help=(
            "Process customers from all sources."
        ),
    )

    args = parser.parse_args()

    load_dotenv(".env")
    search_client = AliyunWebSearch()

    if not search_client.configured:
        raise RuntimeError(
            "ALIYUN_SEARCH_API_KEY is not configured"
        )    

    webhook = os.getenv(
        "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
    )

    if args.apply and not webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL "
            "is not configured"
        )

    with get_connection() as conn:

        rows = get_customers(
            conn,
            limit=args.limit,
            source=args.source,
            all_sources=args.all_sources,
        )

        print(
            f"Customers to inspect: "
            f"{len(rows)}"
        )

        print(
            "Mode: "
            + (
                "APPLY"
                if args.apply
                else "DRY RUN"
            )
        )

        if args.all_sources:
            print(
                "Source filter: ALL"
            )
        else:
            print(
                f"Source filter: "
                f"{args.source}"
            )

        print()

        for row in rows:

            print("=" * 80)

            print(
                f"{row['screening_id']} | "
                f"{row['company_name']} | "
                f"{row['source']}"
            )

            print(
                f"Website: "
                f"{row['company_website'] or 'UNKNOWN'}"
            )

            print(
                f"Current contact: "
                f"{row['contact_name'] or 'NONE'}"
            )

            candidates = find_candidates(
                search_client,
                row["company_name"],
                row["company_website"],
            )

            if not candidates:
                print(
                    "No reliable contact "
                    "candidates found."
                )
                print(
                    "Fallback: keep current contact."
                )
                print()
                continue

            print()
            print(
                "TOP CONTACT CANDIDATES"
            )

            for i, candidate in enumerate(
                candidates[:3],
                start=1,
            ):

                print()
                print(f"#{i}")

                print(
                    f"Score: "
                    f"{candidate['score']}"
                )

                print(
                    f"Name: "
                    f"{candidate['name']}"
                )

                print(
                    f"Role: "
                    f"{candidate['role_display']}"
                )

                print(
                    f"Email: "
                    f"{candidate['email'] or 'UNKNOWN'}"
                )

                print(
                    f"LinkedIn: "
                    f"{candidate['linkedin'] or 'UNKNOWN'}"
                )

                print(
                    f"Source: "
                    f"{candidate['source_type']}"
                )

                print(
                    f"URL: "
                    f"{candidate['source_url']}"
                )

                print(
                    f"Title: "
                    f"{candidate['title']}"
                )

            best = candidates[0]

            print()

            if (
                best["score"] >= 60
                and best["source_type"]
                in {
                    "公司官网",
                    "LinkedIn",
                }
            ):
                print(
                    "Decision: "
                    "AUTO_ACCEPT_MVP"
                )

                if args.apply:

                    applied = apply_candidate(
                        conn,
                        row=row,
                        candidate=best,
                        webhook=webhook,
                    )

                    if applied:
                        print(
                            "Result: SUCCESS"
                        )

            else:
                print(
                    "Decision: "
                    "KEEP_EXISTING_CONTACT"
                )

            print()


if __name__ == "__main__":
    main()
