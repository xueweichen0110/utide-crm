from app.tools.intelligence import (
    search_intelligence,
)


def main():
    results = search_intelligence(
        product_name="Tirzepatide",
        jurisdiction="US",
        limit=5,
    )

    print(
        f"Found {len(results)} results"
    )

    for row in results:
        print("=" * 70)
        print("Product:", row["product_name"])
        print("Company:", row["company_name"])
        print("Category:", row["signal_category"])
        print("Type:", row["signal_type"])
        print("Source:", row["signal_source"])
        print("Record:", row["source_record_id"])
        print("Evidence:", row["evidence"])


if __name__ == "__main__":
    main()
