import json

from app.intelligence.collectors.openfda.drugsfda import (
    search_drugsfda,
    extract_drugsfda_signals,
)

from app.intelligence.collectors.openfda.ndc import (
    search_ndc,
    extract_ndc_signals,
)

from app.intelligence.collectors.openfda.label import (
    search_labels,
    extract_label_signals,
)

from app.intelligence.collectors.openfda.enforcement import (
    search_enforcement,
    extract_enforcement_signals,
)

from app.intelligence.collectors.openfda.shortages import (
    search_shortages,
    extract_shortage_signals,
)

from app.intelligence.collectors.openfda.orangebook import (
    search_orangebook_by_application,
    extract_orangebook_signals,
)


def save_lead_signal(
    conn,
    signal: dict,
):
    conflict_key = (
        signal["product_name"],
        signal["company_name"],
        signal["signal_source"],
        signal.get("source_record_id"),
    )

    with conn.cursor() as cur:

        cur.execute(
            """
            SELECT id
            FROM lead_signals
            WHERE product_name = %s
              AND company_name = %s
              AND signal_source = %s
              AND source_record_id IS NOT DISTINCT FROM %s
            """,
            conflict_key,
        )

        existing = cur.fetchone()

        action = (
            "updated"
            if existing
            else "inserted"
        )

        intervention_names = signal.get(
            "intervention_names"
        )

        raw_data = signal.get(
            "raw_data"
        )

        cur.execute(
            """
            INSERT INTO lead_signals (
                product_name,
                company_name,

                signal_category,
                signal_type,
                signal_source,
                jurisdiction,

                source_record_id,
                source_url,
                evidence,

                sponsor_class,
                study_status,
                product_is_intervention,
                trial_has_us_location,
                intervention_names,

                lead_score,
                priority_level,

                raw_data
            )
            VALUES (
                %s, %s,

                %s, %s, %s, %s,

                %s, %s, %s,

                %s, %s, %s, %s,
                %s::jsonb,

                %s, %s,

                %s::jsonb
            )

            ON CONFLICT (
                product_name,
                company_name,
                signal_source,
                source_record_id
            )
            DO UPDATE SET

                signal_category =
                    EXCLUDED.signal_category,

                signal_type =
                    EXCLUDED.signal_type,

                jurisdiction =
                    EXCLUDED.jurisdiction,

                source_url =
                    EXCLUDED.source_url,

                evidence =
                    EXCLUDED.evidence,

                sponsor_class =
                    EXCLUDED.sponsor_class,

                study_status =
                    EXCLUDED.study_status,

                product_is_intervention =
                    EXCLUDED.product_is_intervention,

                trial_has_us_location =
                    EXCLUDED.trial_has_us_location,

                intervention_names =
                    EXCLUDED.intervention_names,

                lead_score =
                    EXCLUDED.lead_score,

                priority_level =
                    EXCLUDED.priority_level,

                raw_data =
                    EXCLUDED.raw_data,

                updated_at =
                    CURRENT_TIMESTAMP

            RETURNING id
            """,
            (
                signal["product_name"],
                signal["company_name"],

                signal.get("signal_category"),
                signal["signal_type"],
                signal["signal_source"],
                signal.get("jurisdiction"),

                signal.get("source_record_id"),
                signal.get("source_url"),
                signal.get("evidence"),

                signal.get("sponsor_class"),
                signal.get("study_status"),
                signal.get("product_is_intervention"),
                signal.get("trial_has_us_location"),

                (
                    json.dumps(
                        intervention_names
                    )
                    if intervention_names is not None
                    else None
                ),

                signal.get("lead_score"),
                signal.get("priority_level"),

                (
                    json.dumps(
                        raw_data
                    )
                    if raw_data is not None
                    else None
                ),
            ),
        )

        row = cur.fetchone()

    conn.commit()

    return {
        "id": row[0] if row else None,
        "action": action,
    }

def start_intelligence_run(
    conn,
    product_name: str,
    source_name: str,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO intelligence_runs (
                product_name,
                source_name,
                run_started_at,
                run_status
            )
            VALUES (
                %s,
                %s,
                CURRENT_TIMESTAMP,
                'running'
            )
            RETURNING id
            """,
            (
                product_name,
                source_name,
            ),
        )

        row = cur.fetchone()

    conn.commit()

    return row[0]


def finish_intelligence_run(
    conn,
    run_id: int,
    records_found: int,
    records_inserted: int,
    records_updated: int,
    records_unchanged: int = 0,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE intelligence_runs
            SET
                run_finished_at =
                    CURRENT_TIMESTAMP,

                records_found =
                    %s,

                records_inserted =
                    %s,

                records_updated =
                    %s,

                records_unchanged =
                    %s,

                run_status =
                    'success'

            WHERE id = %s
            """,
            (
                records_found,
                records_inserted,
                records_updated,
                records_unchanged,
                run_id,
            ),
        )

    conn.commit()


def fail_intelligence_run(
    conn,
    run_id: int,
    error_message: str,
):
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE intelligence_runs
            SET
                run_finished_at =
                    CURRENT_TIMESTAMP,

                run_status =
                    'failed',

                error_message =
                    %s

            WHERE id = %s
            """,
            (
                str(error_message),
                run_id,
            ),
        )

    conn.commit()

def research_fda_product(
    conn,
    product_name: str,
):
    """
    Run all configured openFDA collectors for one product.

    Sources:
    - Drugs@FDA
    - NDC Directory
    - Product Labeling
    - Enforcement / Recall
    - Drug Shortages
    - Orange Book

    Orange Book applications are discovered automatically
    from Drugs@FDA results.

    Each source writes one intelligence_runs record.
    """

    overall_result = {
        "product_name": product_name,

        "drugsfda": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "ndc": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "label": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "enforcement": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "shortages": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "orangebook": {
            "found": 0,
            "inserted": 0,
            "updated": 0,
        },

        "applications": [],
        "errors": [],
    }

    # --------------------------------------------------
    # Helper: save a batch of normalized signals
    # --------------------------------------------------

    def save_signals(
        signals,
    ):
        inserted = 0
        updated = 0

        for signal in signals:
            save_result = save_lead_signal(
                conn,
                signal,
            )

            action = save_result.get(
                "action"
            )

            if action == "inserted":
                inserted += 1

            elif action == "updated":
                updated += 1

        return inserted, updated

    # --------------------------------------------------
    # Helper: run a normal collector
    # --------------------------------------------------

    def run_source(
        source_name,
        result_key,
        search_func,
        extract_func,
        limit=100,
    ):
        run_id = start_intelligence_run(
            conn,
            product_name,
            source_name,
        )

        try:
            data = search_func(
                product_name,
                limit=limit,
            )

            signals = extract_func(
                product_name,
                data,
            )

            inserted, updated = (
                save_signals(
                    signals
                )
            )

            overall_result[result_key][
                "found"
            ] = len(signals)

            overall_result[result_key][
                "inserted"
            ] = inserted

            overall_result[result_key][
                "updated"
            ] = updated

            finish_intelligence_run(
                conn,
                run_id,
                records_found=len(
                    signals
                ),
                records_inserted=inserted,
                records_updated=updated,
                records_unchanged=0,
            )

            return signals

        except Exception as exc:
            fail_intelligence_run(
                conn,
                run_id,
                str(exc),
            )

            overall_result[
                "errors"
            ].append(
                {
                    "source":
                        source_name,

                    "error":
                        str(exc),
                }
            )

            return []

    # ==================================================
    # 1. Drugs@FDA
    # ==================================================

    drugsfda_signals = run_source(
        source_name="openFDA_DrugsFDA",
        result_key="drugsfda",
        search_func=search_drugsfda,
        extract_func=extract_drugsfda_signals,
        limit=50,
    )

    # Discover application numbers for Orange Book.
    applications = set()

    for signal in drugsfda_signals:
        source_record_id = signal.get(
            "source_record_id"
        )

        if not source_record_id:
            continue

        application_number = (
            str(source_record_id)
            .upper()
            .replace("NDA", "")
            .replace("ANDA", "")
            .strip()
        )

        if application_number:
            applications.add(
                application_number
            )

    overall_result[
        "applications"
    ] = sorted(applications)

    # ==================================================
    # 2. NDC Directory
    # ==================================================

    run_source(
        source_name="openFDA_NDC",
        result_key="ndc",
        search_func=search_ndc,
        extract_func=extract_ndc_signals,
        limit=100,
    )

    # ==================================================
    # 3. Product Labeling
    # ==================================================

    run_source(
        source_name="openFDA_Label",
        result_key="label",
        search_func=search_labels,
        extract_func=extract_label_signals,
        limit=100,
    )

    # ==================================================
    # 4. Enforcement / Recall
    # ==================================================

    run_source(
        source_name="openFDA_Enforcement",
        result_key="enforcement",
        search_func=search_enforcement,
        extract_func=extract_enforcement_signals,
        limit=100,
    )

    # ==================================================
    # 5. Drug Shortages
    # ==================================================

    run_source(
        source_name="openFDA_Shortages",
        result_key="shortages",
        search_func=search_shortages,
        extract_func=extract_shortage_signals,
        limit=100,
    )

    # ==================================================
    # 6. Orange Book
    # ==================================================

    orangebook_run_id = (
        start_intelligence_run(
            conn,
            product_name,
            "openFDA_OrangeBook",
        )
    )

    try:
        orangebook_found = 0
        orangebook_inserted = 0
        orangebook_updated = 0

        for application_number in sorted(
            applications
        ):
            data = (
                search_orangebook_by_application(
                    application_number,
                    limit=99,
                )
            )

            signals = (
                extract_orangebook_signals(
                    product_name,
                    data,
                )
            )

            orangebook_found += len(
                signals
            )

            inserted, updated = (
                save_signals(
                    signals
                )
            )

            orangebook_inserted += (
                inserted
            )

            orangebook_updated += (
                updated
            )

        overall_result[
            "orangebook"
        ]["found"] = orangebook_found

        overall_result[
            "orangebook"
        ]["inserted"] = (
            orangebook_inserted
        )

        overall_result[
            "orangebook"
        ]["updated"] = (
            orangebook_updated
        )

        finish_intelligence_run(
            conn,
            orangebook_run_id,
            records_found=orangebook_found,
            records_inserted=(
                orangebook_inserted
            ),
            records_updated=(
                orangebook_updated
            ),
            records_unchanged=0,
        )

    except Exception as exc:
        fail_intelligence_run(
            conn,
            orangebook_run_id,
            str(exc),
        )

        overall_result[
            "errors"
        ].append(
            {
                "source":
                    "openFDA_OrangeBook",

                "error":
                    str(exc),
            }
        )

    return overall_result