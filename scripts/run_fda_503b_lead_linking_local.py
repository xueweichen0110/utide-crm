from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import argparse
import os
from collections import defaultdict

from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.db import get_connection
from app.fda_lead_linking import normalize_company_name
from app.sync_engine import build_wecom_values
from app.wecom_client import send_add_record, send_update_record


LEAD_FIELD_MAP = {
    "company_name": "fPMGcR",
    "source": "fa6nzk",
    "contact_name": "fMzwKj",
    "contact_email": "fIqpFX",
    "contact_phone": "fFsimI",
    "website": "fUDmDn",
    "address": "faRmYD",
}

LEAD_FIELD_TYPES = {
    "company_name": "text",
    "source": "text",
    "contact_name": "text",
    "contact_email": "email",
    "contact_phone": "phone",
    "website": "url",
    "address": "text",
}

FDA_FIELD_MAP = {
    "ai_lead_record_ids": "f1VA7G",
    "entered_ai_screening": "f4zv6L",
}

FDA_FIELD_TYPES = {
    "ai_lead_record_ids": "two_way_link_records",
    "entered_ai_screening": "checkbox",
}


def get_data(conn):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT
                id,
                company_name,
                source,
                wecom_record_id
            FROM lead_screening_results
            WHERE company_name IS NOT NULL
        """)
        leads = cur.fetchall()

        cur.execute("""
            SELECT *
            FROM fda_503b_facilities
            WHERE
                facility_name IS NOT NULL
                AND wecom_record_id IS NOT NULL
                AND COALESCE(entered_ai_screening, FALSE) = FALSE
            ORDER BY id
        """)
        facilities = cur.fetchall()

    return leads, facilities


def build_lead_index(leads):
    index = defaultdict(list)

    for lead in leads:
        key = normalize_company_name(lead["company_name"])
        index[key].append(lead)

    return index


def make_new_lead_payload(facility):
    address_parts = [
        facility.get("city"),
        facility.get("state"),
    ]
    address = ", ".join(
        x for x in address_parts if x
    )

    data = {
        "company_name": facility["facility_name"],
        "source": "FDA 503B",
        "contact_name": facility.get("contact_name"),
        "contact_phone": facility.get("contact_phone"),
        "address": address or None,
    }

    return build_wecom_values(
        data,
        LEAD_FIELD_MAP,
        LEAD_FIELD_TYPES,
    )

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    load_dotenv(".env")

    lead_webhook = os.getenv("WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL")
    fda_webhook = os.getenv("WECOM_FDA_503B_WEBHOOK_URL")

    if not lead_webhook:
        raise RuntimeError(
            "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL is not configured"
        )

    if not fda_webhook:
        raise RuntimeError(
            "WECOM_FDA_503B_WEBHOOK_URL is not configured"
        )

    with get_connection() as conn:
        leads, facilities = get_data(conn)
        lead_index = build_lead_index(leads)

        selected = facilities[:args.limit]

        print(f"Pending FDA facilities: {len(facilities)}")
        print(f"Processing: {len(selected)}")
        print(f"Mode: {'APPLY' if args.apply else 'DRY RUN'}")
        print()

        for facility in selected:
            fid = facility["id"]
            name = facility["facility_name"]
            key = normalize_company_name(name)

            matches = lead_index.get(key, [])

            if len(matches) > 1:
                print(
                    f"BLOCKED #{fid} | {name} | "
                    f"ambiguous local AI customer match"
                )
                continue

            if len(matches) == 1:
                lead = matches[0]
                lead_record_id = lead["wecom_record_id"]

                if not lead_record_id:
                    print(
                        f"BLOCKED #{fid} | {name} | "
                        "existing AI customer has no wecom_record_id"
                    )
                    continue

                print(
                    f"MATCH #{fid} | {name} "
                    f"→ existing AI #{lead['id']} "
                    f"→ {lead_record_id}"
                )

                if not args.apply:
                    continue

            else:
                print(f"CREATE #{fid} | {name}")

                if not args.apply:
                    continue

                payload = make_new_lead_payload(facility)

                lead_record_id = send_add_record(
                    lead_webhook,
                    payload,
                )

                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT nextval('lead_screening_results_id_seq')
                    """)
                    new_lead_id = cur.fetchone()[0]

                    screening_id = f"LS-{new_lead_id:06d}"

                    address_parts = [
                        facility.get("city"),
                        facility.get("state"),
                    ]
                    company_address = ", ".join(
                        x for x in address_parts if x
                    ) or None

                    cur.execute(
                        """
                        INSERT INTO lead_screening_results
                            (
                                id,
                                screening_id,
                                company_name,
                                source,
                                contact_name,
                                contact_phone,
                                company_address,
                                contact_source_url,
                                wecom_record_id,
                                sync_status,
                                last_synced_at
                            )
                        VALUES
                            (
                                %s, %s, %s, %s,
                                %s, %s, %s, %s,
                                %s, 'synced', now()
                            )
                        """,
                        (
                            new_lead_id,
                            screening_id,
                            name,
                            "FDA 503B",
                            facility.get("contact_name"),
                            facility.get("contact_phone"),
                            company_address,
                            facility.get("source_url"),
                            lead_record_id,
                        ),
                    )

                conn.commit()

                print(
                    f"  Created AI customer #{new_lead_id} "
                    f"→ {lead_record_id}"
                )

                lead_index[key].append({
                    "id": new_lead_id,
                    "company_name": name,
                    "source": "FDA 503B",
                    "wecom_record_id": lead_record_id,
                })

            fda_values = build_wecom_values(
                {
                    "ai_lead_record_ids": [lead_record_id],
                    "entered_ai_screening": True,
                },
                FDA_FIELD_MAP,
                FDA_FIELD_TYPES,
            )

            send_update_record(
                fda_webhook,
                facility["wecom_record_id"],
                fda_values,
            )

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE fda_503b_facilities
                    SET
                        ai_lead_record_id = %s,
                        entered_ai_screening = TRUE
                    WHERE id = %s
                    """,
                    (
                        lead_record_id,
                        fid,
                    ),
                )

            conn.commit()

            print(
                f"  Linked FDA #{fid} "
                f"→ AI {lead_record_id}"
            )


if __name__ == "__main__":
    main()
