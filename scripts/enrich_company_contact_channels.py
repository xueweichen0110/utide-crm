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


EMAIL_PRIORITY = [
    ("procurement", 100),
    ("purchasing", 100),
    ("sourcing", 95),
    ("orders", 90),
    ("sales", 85),
    ("businessdevelopment", 80),
    ("business-development", 80),
    ("bd", 75),
    ("info", 50),
    ("contact", 45),
]


BLOCKED_DOMAINS = {
    "linkedin.com",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "wikipedia.org",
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
}


def clean_domain(url):
    if not url:
        return None

    try:
        domain = urlparse(url).netloc.lower()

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


def extract_emails(text):
    if not text:
        return []

    emails = re.findall(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        text,
    )

    clean = []

    for email in emails:
        email = email.strip(".,;:()[]<>").lower()

        if email not in clean:
            clean.append(email)

    return clean


def score_email(email):
    local = email.split("@")[0].lower()

    best_score = 0
    best_type = "other"

    for keyword, score in EMAIL_PRIORITY:
        if keyword in local and score > best_score:
            best_score = score
            best_type = keyword

    if best_score == 0:
        best_score = 30

    return best_score, best_type


def extract_phone(text):
    if not text:
        return None

    patterns = [
        r"\+?1[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}",
        r"\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            return match.group(0)

    return None


def normalize_company_words(name):
    text = (name or "").lower()

    text = re.sub(
        r"\b(inc|incorporated|llc|ltd|limited|corp|corporation|company|co)\b",
        " ",
        text,
    )

    text = re.sub(r"[^a-z0-9]+", " ", text)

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
        if len(word) >= 3 and word not in stop_words
    }


def company_relevance(company_name, title, body, url):
    company_words = normalize_company_words(company_name)

    if not company_words:
        return False

    combined = f"{title} {body}".lower()

    matched = {
        word
        for word in company_words
        if word in combined
    }

    domain = clean_domain(url)
    domain_text = (domain or "").replace("-", " ").replace(".", " ")

    domain_matches = {
        word
        for word in company_words
        if word in domain_text
    }

    total = matched | domain_matches

    if len(company_words) == 1:
        return len(total) >= 1

    return len(total) >= 2


def find_channels(company_name, known_website=None):
    queries = [
        f'"{company_name}" contact email',
        f'"{company_name}" orders email',
        f'"{company_name}" sales email',
        f'"{company_name}" phone',
    ]

    if known_website:
        domain = clean_domain(known_website)

        if domain:
            queries.extend([
                f'site:{domain} contact',
                f'site:{domain} "@{domain}"',
                f'site:{domain} orders',
                f'site:{domain} sales',
            ])

    website_candidates = {}
    email_candidates = {}
    phone_candidates = {}
    contact_pages = {}

    for query in queries:
        try:
            results = DDGS().text(
                query,
                max_results=8,
            )
        except Exception as exc:
            print(
                f"  Search warning: "
                f"{type(exc).__name__}"
            )
            continue

        for result in results:
            url = result.get("href") or result.get("url")
            title = " ".join(
                (result.get("title") or "").split()
            )
            body = " ".join(
                (result.get("body") or "").split()
            )

            if not url:
                continue

            domain = clean_domain(url)

            if is_blocked_domain(domain):
                continue

            if not company_relevance(
                company_name,
                title,
                body,
                url,
            ):
                continue

            combined = f"{title} {body}"

            # Website candidate
            website_score = 0

            company_words = normalize_company_words(
                company_name
            )

            domain_text = (
                (domain or "")
                .replace("-", " ")
                .replace(".", " ")
            )

            for word in company_words:
                if word in domain_text:
                    website_score += 5

            try:
                path = urlparse(url).path.strip("/")
                if not path:
                    website_score += 3
            except Exception:
                pass

            old = website_candidates.get(domain)

            candidate = {
                "url": f"https://{domain}",
                "domain": domain,
                "score": website_score,
                "title": title,
            }

            if (
                not old
                or candidate["score"] > old["score"]
            ):
                website_candidates[domain] = candidate

            # Contact page candidate
            path_lower = urlparse(url).path.lower()

            if any(
                keyword in path_lower
                for keyword in [
                    "contact",
                    "customer-service",
                    "support",
                    "orders",
                    "sales",
                ]
            ):
                contact_pages[url] = {
                    "url": url,
                    "title": title,
                }

            # Email candidates
            for email in extract_emails(combined):
                score, email_type = score_email(email)

                # Strong bonus if email domain matches page domain
                email_domain = email.split("@")[-1]

                if (
                    domain
                    and (
                        email_domain == domain
                        or email_domain.endswith(
                            "." + domain
                        )
                    )
                ):
                    score += 25

                old = email_candidates.get(email)

                candidate = {
                    "email": email,
                    "score": score,
                    "type": email_type,
                    "source_url": url,
                }

                if (
                    not old
                    or candidate["score"] > old["score"]
                ):
                    email_candidates[email] = candidate

            # Phone candidate
            phone = extract_phone(combined)

            if phone:
                phone_candidates[phone] = {
                    "phone": phone,
                    "source_url": url,
                }

    websites = sorted(
        website_candidates.values(),
        key=lambda x: x["score"],
        reverse=True,
    )

    emails = sorted(
        email_candidates.values(),
        key=lambda x: x["score"],
        reverse=True,
    )

    phones = list(phone_candidates.values())

    pages = list(contact_pages.values())

    return {
        "websites": websites,
        "emails": emails,
        "phones": phones,
        "contact_pages": pages,
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=5,
    )

    args = parser.parse_args()

    load_dotenv(".env")

    with get_connection() as conn:
        with conn.cursor(
            row_factory=dict_row
        ) as cur:

            cur.execute(
                """
                SELECT
                    id,
                    screening_id,
                    company_name,
                    company_website,
                    contact_email,
                    contact_phone,
                    contact_name,
                    wecom_record_id
                FROM lead_screening_results
                WHERE
                    source = 'FDA 503B'
                    AND wecom_record_id IS NOT NULL
                ORDER BY id
                LIMIT %s
                """,
                (args.limit,),
            )

            rows = cur.fetchall()

    print(f"Customers to inspect: {len(rows)}")
    print()

    for row in rows:

        print("=" * 80)

        print(
            f"{row['screening_id']} | "
            f"{row['company_name']}"
        )

        print(
            f"Current website: "
            f"{row['company_website'] or 'UNKNOWN'}"
        )

        print(
            f"Current email: "
            f"{row['contact_email'] or 'UNKNOWN'}"
        )

        print(
            f"Current phone: "
            f"{row['contact_phone'] or 'UNKNOWN'}"
        )

        result = find_channels(
            row["company_name"],
            row["company_website"],
        )

        print()
        print("WEBSITE CANDIDATES")

        for item in result["websites"][:3]:
            print(
                f"  score={item['score']} "
                f"{item['url']} | "
                f"{item['title']}"
            )

        print()
        print("EMAIL CANDIDATES")

        if result["emails"]:
            for item in result["emails"][:5]:
                print(
                    f"  score={item['score']} "
                    f"{item['email']} "
                    f"[{item['type']}] "
                    f"{item['source_url']}"
                )
        else:
            print("  None")

        print()
        print("PHONE CANDIDATES")

        if result["phones"]:
            for item in result["phones"][:3]:
                print(
                    f"  {item['phone']} "
                    f"{item['source_url']}"
                )
        else:
            print("  None")

        print()
        print("CONTACT PAGES")

        if result["contact_pages"]:
            for item in result["contact_pages"][:3]:
                print(
                    f"  {item['url']} | "
                    f"{item['title']}"
                )
        else:
            print("  None")

        print()


if __name__ == "__main__":
    main()
