from playwright.sync_api import sync_playwright


URL = (
    "https://iacprx.bullseyelocations.com/pages/compounders"
    "?f=1&urlParent=https://a4pc.org/find-a-compounder"
)


def main():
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

        print("Searching Houston...")

        page.locator("#txtCityStateZip").fill("77002")
        page.locator("#ContentPlaceHolder1_radiusList").select_option("50")
        page.locator("#ContentPlaceHolder1_searchButton").click()

        page.wait_for_timeout(8000)

        locator = page.get_by_text("Revive Rx", exact=True)

        print("Revive Rx count:", locator.count())

        if locator.count() > 0:
            element = locator.first

            print("\nELEMENT HTML:")
            print(
                element.evaluate(
                    "(el) => el.outerHTML"
                )
            )

            print("\nPARENT HTML:")
            print(
                element.evaluate(
                    "(el) => el.parentElement.outerHTML"
                )
            )

            print("\nGRANDPARENT HTML:")
            print(
                element.evaluate(
                    "(el) => el.parentElement.parentElement.outerHTML"
                )
            )

            print("\nGREAT-GRANDPARENT HTML:")
            print(
                element.evaluate(
                    "(el) => el.parentElement.parentElement.parentElement.outerHTML"
                )
            )

        input("\nPress Enter to close browser...")

        browser.close()


if __name__ == "__main__":
    main()
