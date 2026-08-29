from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


def main():
    data = request_openfda(
        endpoint="/drug/shortages.json",
        limit=5,
    )

    results = data.get("results", [])

    print(f"Raw results: {len(results)}")

    for record in results:
        print("=" * 70)
        print("Generic name:", record.get("generic_name"))
        print("Company:", record.get("company_name"))
        print("Status:", record.get("status"))
        print("Availability:", record.get("availability"))
        print("Shortage reason:", record.get("shortage_reason"))


if __name__ == "__main__":
    main()
