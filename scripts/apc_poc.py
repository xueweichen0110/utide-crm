from pathlib import Path
from datetime import datetime, timezone
import csv

from playwright.sync_api import sync_playwright


URL = (
    "https://iacprx.bullseyelocations.com/pages/compounders"
    "?f=1&urlParent=https://a4pc.org/find-a-compounder"
)

ZIP_CODE = "77002"
RADIUS = "50"

OUTPUT = Path("data/apc_houston_poc.csv")


def text_or_blank(card, selector):
    locator = card.locator(selector)
    if locator.count() == 0:
        return ""
    return locator.first.inner_text().strip()


def attr_or_blank(card, selector, attr):
    locator = card.locator(selector)
    if locator.count() == 0:
        return ""
    return (locator.first.get_attribute(attr) or "").strip()


def normalize_website(url):
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    return url


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)

        page = browser.new_page(
            viewport={"width": 1440, "height": 1000}
        )

        print("Opening APC locator...")

        page.goto(
            URL,
            wait_until="domcontentloaded",
            timeout=60000,
        )

        page.wait_for_selector("#txtCityStateZip", timeout=30000)

        print(f"Searching ZIP {ZIP_CODE}, radius {RADIUS} miles...")

        page.locator("#txtCityStateZip").fill(ZIP_CODE)

        page.locator(
            "#ContentPlaceHolder1_radiusList"
        ).select_option(RADIUS)

        page.locator(
            "#ContentPlaceHolder1_searchButton"
        ).click()

        page.wait_for_timeout(8000)

        cards = page.locator("div.itemWrap.clear")

        count = cards.count()

        print(f"Result cards found: {count}")

        rows = []

        for i in range(count):
            card = cards.nth(i)

            location_id = attr_or_blank(
                card,
                'input[id*="LocationId"]',
                "value",
            )

            customer_name = text_or_blank(
                card,
                '[itemprop="name"]',
            )

            street_address = text_or_blank(
                card,
                '[itemprop="streetAddress"]',
            )

            city = text_or_blank(
                card,
                '[itemprop="addressLocality"]',
            )

            state = text_or_blank(
                card,
                '[itemprop="addressRegion"]',
            )

            zip_code = text_or_blank(
                card,
                '[itemprop="postalCode"]',
            )

            phone = attr_or_blank(
                card,
                'span[itemprop="telephone"][data-content]',
                "data-content",
            )

            website = normalize_website(
                attr_or_blank(
                    card,
                    "a#website",
                    "href",
                )
            )

            latitude = attr_or_blank(
                card,
                'meta[itemprop="latitude"]',
                "content",
            )

            longitude = attr_or_blank(
                card,
                'meta[itemprop="longitude"]',
                "content",
            )

            distance = text_or_blank(
                card,
                ".resultsDist span",
            )

            row = {
                "source_external_id": location_id,
                "customer_name": customer_name,
                "street_address": street_address,
                "city": city,
                "state": state,
                "zip_code": zip_code,
                "country": "US",
                "phone": phone,
                "website": website,
                "latitude": latitude,
                "longitude": longitude,
                "distance": distance,
                "source": "APC",
                "source_query": f"{ZIP_CODE} / {RADIUS} miles",
                "source_url": URL,
                "collected_at": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            rows.append(row)

            print(
                f"{i + 1:02d}. "
                f"{customer_name} | "
                f"{city}, {state} | "
                f"{phone}"
            )

        fieldnames = [
            "source_external_id",
            "customer_name",
            "street_address",
            "city",
            "state",
            "zip_code",
            "country",
            "phone",
            "website",
            "latitude",
            "longitude",
            "distance",
            "source",
            "source_query",
            "source_url",
            "collected_at",
        ]

        with OUTPUT.open(
            "w",
            newline="",
            encoding="utf-8-sig",
        ) as f:
            writer = csv.DictWriter(
                f,
                fieldnames=fieldnames,
            )

            writer.writeheader()
            writer.writerows(rows)

        print(f"\nSaved {len(rows)} rows to:")
        print(OUTPUT)

        browser.close()


if __name__ == "__main__":
    main()
