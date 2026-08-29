from app.intelligence.collectors.openfda.client import (
    request_openfda,
)


def main():
    data = request_openfda(
        endpoint="/drug/drugsfda.json",
        limit=2,
    )

    results = data.get("results", [])

    print(f"Found {len(results)} results")

    for record in results:
        print("=" * 70)
        print("Application:", record.get("application_number"))
        print("Sponsor:", record.get("sponsor_name"))


if __name__ == "__main__":
    main()
