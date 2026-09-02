from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from playwright.sync_api import sync_playwright


URL = (
    "https://iacprx.bullseyelocations.com/pages/compounders"
    "?f=1&urlParent=https://a4pc.org/find-a-compounder"
)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "apc_us.csv"
DEFAULT_CHECKPOINT = PROJECT_ROOT / "data" / "apc_us_checkpoint.json"

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut",
    "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida",
    "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky",
    "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

# APC rejects state-only searches. These valid city/state anchors provide
# overlapping 200-mile coverage around US population centers.
SEARCH_POINTS = {
    "AL": ["Birmingham, AL", "Montgomery, AL", "Mobile, AL", "Huntsville, AL"],
    "AK": ["Anchorage, AK", "Fairbanks, AK", "Juneau, AK"],
    "AZ": ["Phoenix, AZ", "Tucson, AZ", "Flagstaff, AZ"],
    "AR": ["Little Rock, AR", "Fayetteville, AR"],
    "CA": ["Los Angeles, CA", "San Diego, CA", "San Francisco, CA", "Sacramento, CA", "Fresno, CA", "Redding, CA"],
    "CO": ["Denver, CO", "Colorado Springs, CO", "Grand Junction, CO"],
    "CT": ["Hartford, CT"], "DE": ["Wilmington, DE"], "DC": ["Washington, DC"],
    "FL": ["Miami, FL", "Orlando, FL", "Tampa, FL", "Jacksonville, FL", "Tallahassee, FL", "Pensacola, FL"],
    "GA": ["Atlanta, GA", "Savannah, GA"], "HI": ["Honolulu, HI", "Hilo, HI"],
    "ID": ["Boise, ID", "Idaho Falls, ID"], "IL": ["Chicago, IL", "Springfield, IL"],
    "IN": ["Indianapolis, IN", "Fort Wayne, IN", "Evansville, IN"],
    "IA": ["Des Moines, IA", "Cedar Rapids, IA"], "KS": ["Wichita, KS", "Topeka, KS"],
    "KY": ["Louisville, KY", "Lexington, KY"],
    "LA": ["New Orleans, LA", "Baton Rouge, LA", "Shreveport, LA"],
    "ME": ["Portland, ME", "Bangor, ME"], "MD": ["Baltimore, MD"],
    "MA": ["Boston, MA", "Springfield, MA"],
    "MI": ["Detroit, MI", "Grand Rapids, MI", "Marquette, MI"],
    "MN": ["Minneapolis, MN", "Duluth, MN"], "MS": ["Jackson, MS", "Gulfport, MS"],
    "MO": ["St. Louis, MO", "Kansas City, MO", "Springfield, MO"],
    "MT": ["Billings, MT", "Missoula, MT", "Great Falls, MT"],
    "NE": ["Omaha, NE", "North Platte, NE"], "NV": ["Las Vegas, NV", "Reno, NV"],
    "NH": ["Manchester, NH"], "NJ": ["Newark, NJ"],
    "NM": ["Albuquerque, NM", "Las Cruces, NM"],
    "NY": ["New York, NY", "Buffalo, NY", "Albany, NY", "Syracuse, NY"],
    "NC": ["Charlotte, NC", "Raleigh, NC", "Wilmington, NC", "Asheville, NC"],
    "ND": ["Fargo, ND", "Bismarck, ND"],
    "OH": ["Cleveland, OH", "Columbus, OH", "Cincinnati, OH"],
    "OK": ["Oklahoma City, OK", "Tulsa, OK"],
    "OR": ["Portland, OR", "Eugene, OR", "Medford, OR", "Bend, OR"],
    "PA": ["Philadelphia, PA", "Pittsburgh, PA", "Harrisburg, PA"],
    "RI": ["Providence, RI"],
    "SC": ["Columbia, SC", "Charleston, SC", "Greenville, SC"],
    "SD": ["Sioux Falls, SD", "Rapid City, SD"],
    "TN": ["Nashville, TN", "Memphis, TN", "Knoxville, TN"],
    "TX": ["Houston, TX", "Dallas, TX", "Austin, TX", "San Antonio, TX", "El Paso, TX", "Lubbock, TX", "Amarillo, TX", "Corpus Christi, TX"],
    "UT": ["Salt Lake City, UT", "St. George, UT"], "VT": ["Burlington, VT"],
    "VA": ["Richmond, VA", "Norfolk, VA", "Roanoke, VA"],
    "WA": ["Seattle, WA", "Spokane, WA", "Yakima, WA"],
    "WV": ["Charleston, WV", "Morgantown, WV"],
    "WI": ["Milwaukee, WI", "Madison, WI", "Green Bay, WI"],
    "WY": ["Cheyenne, WY", "Casper, WY"],
}

FIELDNAMES = [
    "source_external_id", "customer_name", "street_address", "city", "state",
    "zip_code", "country", "phone", "website", "latitude", "longitude",
    "distance", "source", "source_query", "source_url", "collected_at",
]


def text_or_blank(card, selector):
    locator = card.locator(selector)
    return locator.first.inner_text().strip() if locator.count() else ""


def attr_or_blank(card, selector, attribute):
    locator = card.locator(selector)
    if not locator.count():
        return ""
    return (locator.first.get_attribute(attribute) or "").strip()


def normalize_website(url):
    return "https:" + url if url.startswith("//") else url


def parse_state_list(value):
    if not value:
        return list(US_STATES)
    states = [item.strip().upper() for item in value.split(",") if item.strip()]
    unknown = [state for state in states if state not in US_STATES]
    if unknown:
        raise ValueError(f"Unknown state codes: {', '.join(unknown)}")
    return states


def load_checkpoint(path):
    if not path.exists():
        return {"completed_queries": [], "rows": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("completed_queries", [])
    data.setdefault("rows", {})
    return data


def save_progress(checkpoint_path, output_path, checkpoint):
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = checkpoint_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(checkpoint, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(checkpoint_path)

    rows = sorted(
        checkpoint["rows"].values(),
        key=lambda row: (row.get("state", ""), row.get("customer_name", "")),
    )
    with output_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def parse_cards(page, location):
    rows = []
    cards = page.locator("div.itemWrap.clear")
    for index in range(cards.count()):
        card = cards.nth(index)
        external_id = attr_or_blank(card, 'input[id*="LocationId"]', "value")
        name = text_or_blank(card, '[itemprop="name"]')
        if not external_id or not name:
            continue
        website = normalize_website(attr_or_blank(card, "a#website", "href"))
        rows.append({
            "source_external_id": external_id,
            "customer_name": name,
            "street_address": text_or_blank(card, '[itemprop="streetAddress"]'),
            "city": text_or_blank(card, '[itemprop="addressLocality"]'),
            "state": text_or_blank(card, '[itemprop="addressRegion"]'),
            "zip_code": text_or_blank(card, '[itemprop="postalCode"]'),
            "country": "US",
            "phone": attr_or_blank(card, 'span[itemprop="telephone"][data-content]', "data-content"),
            "website": website,
            "latitude": attr_or_blank(card, 'meta[itemprop="latitude"]', "content"),
            "longitude": attr_or_blank(card, 'meta[itemprop="longitude"]', "content"),
            "distance": text_or_blank(card, ".resultsDist span"),
            "source": "APC",
            "source_query": f"{location} / 200 miles",
            "source_url": URL,
            "collected_at": datetime.now(timezone.utc).isoformat(),
        })
    return rows


def search_location(page, location, timeout_ms):
    page.goto(URL, wait_until="domcontentloaded", timeout=timeout_ms)
    page.locator("#ctl00_ContentPlaceHolder1_countryList").select_option("1")
    page.locator("#txtCityStateZip").fill(location)
    page.locator("#ContentPlaceHolder1_radiusList").select_option("200")
    page.locator("#ContentPlaceHolder1_searchButton").click()
    page.wait_for_timeout(8000)
    coordinates = (
        page.locator("#hfOrigCoords").get_attribute("value") or ""
    ).strip()
    if not coordinates:
        raise RuntimeError(f"APC did not resolve a valid location: {location}")
    return parse_cards(page, location)


def main():
    parser = argparse.ArgumentParser(description="Collect APC directory results across the United States")
    parser.add_argument("--states", help="Comma-separated state codes; default is all 50 states plus DC")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between location searches")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=60, help="Page timeout in seconds")
    parser.add_argument("--headed", action="store_true", help="Show the browser window")
    parser.add_argument("--restart", action="store_true", help="Ignore the existing checkpoint")
    args = parser.parse_args()

    states = parse_state_list(args.states)
    checkpoint = {"completed_queries": [], "rows": {}} if args.restart else load_checkpoint(args.checkpoint)
    completed = set(checkpoint["completed_queries"])
    queries = [
        (state_code, location)
        for state_code in states
        for location in SEARCH_POINTS[state_code]
    ]

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        try:
            for position, (state_code, location) in enumerate(queries, start=1):
                if location in completed:
                    print(f"[{position:03d}/{len(queries):03d}] {location}: checkpoint skip")
                    continue

                for attempt in range(1, args.retries + 2):
                    try:
                        rows = search_location(page, location, args.timeout * 1000)
                        for row in rows:
                            checkpoint["rows"][row["source_external_id"]] = row
                        checkpoint["completed_queries"].append(location)
                        completed.add(location)
                        save_progress(args.checkpoint, args.output, checkpoint)
                        print(
                            f"[{position:03d}/{len(queries):03d}] {location}: "
                            f"{len(rows)} found, {len(checkpoint['rows'])} unique total"
                        )
                        break
                    except Exception as error:
                        if attempt > args.retries:
                            raise RuntimeError(f"{location} failed after {attempt} attempts") from error
                        print(f"[{position:03d}/{len(queries):03d}] {location}: retry {attempt}")
                        time.sleep(max(args.delay, 1))
                time.sleep(max(args.delay, 0))
        finally:
            browser.close()

    print(f"Saved {len(checkpoint['rows'])} unique APC candidates to {args.output}")


if __name__ == "__main__":
    main()
