from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.db import get_connection


def main():
    with get_connection() as conn:
        with conn.cursor() as cur:

            # -------------------------------------------------
            # 1. Recalculate all candidate flags
            # -------------------------------------------------

            cur.execute("""
                UPDATE lead_signals
                SET is_customer_candidate = FALSE
            """)

            # -------------------------------------------------
            # 2. ClinicalTrials commercial candidates
            #
            # MVP rule:
            # - sponsor_class = INDUSTRY
            # - high priority OR lead_score >= 70
            # - company name exists
            # - remove obvious academic / hospital entities
            # -------------------------------------------------

            cur.execute("""
                UPDATE lead_signals
                SET is_customer_candidate = TRUE
                WHERE
                    signal_source = 'clinicaltrials.gov'

                    AND company_name IS NOT NULL
                    AND TRIM(company_name) <> ''

                    AND LOWER(
                        TRIM(
                            COALESCE(
                                sponsor_class,
                                ''
                            )
                        )
                    ) = 'industry'

                    AND (
                        priority_level = 'high'
                        OR COALESCE(lead_score, 0) >= 70
                    )

                    -- Remove obvious non-commercial institutions
                    AND LOWER(company_name)
                        NOT LIKE '%university%'

                    AND LOWER(company_name)
                        NOT LIKE '%hospital%'

                    AND LOWER(company_name)
                        NOT LIKE '%medical center%'

                    AND LOWER(company_name)
                        NOT LIKE '%academic center%'

                    AND LOWER(company_name)
                        NOT LIKE '%health science center%'

                    AND LOWER(company_name)
                        NOT LIKE '%clinic%'

                    -- Remove obvious individual investigators
                    AND LOWER(TRIM(company_name))
                        NOT LIKE 'dr. %'

                    AND LOWER(TRIM(company_name))
                        NOT LIKE 'dr %'

                    AND LOWER(TRIM(company_name))
                        NOT LIKE 'prof. %'

                    AND LOWER(TRIM(company_name))
                        NOT LIKE 'professor %'
            """)

            # -------------------------------------------------
            # 3. Current MVP:
            # openFDA sources are NOT automatically marked.
            #
            # Their existing score distribution currently shows
            # no 70+ / high-priority records, so we keep them
            # as evidence but do not auto-create leads yet.
            # -------------------------------------------------

            cur.execute("""
                SELECT COUNT(*)
                FROM lead_signals
                WHERE is_customer_candidate = TRUE
            """)

            candidate_signals = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(DISTINCT LOWER(TRIM(company_name)))
                FROM lead_signals
                WHERE is_customer_candidate = TRUE
            """)

            candidate_companies = cur.fetchone()[0]

            print(
                "Candidate signals:",
                candidate_signals,
            )

            print(
                "Distinct candidate companies:",
                candidate_companies,
            )

            # -------------------------------------------------
            # 4. Preview candidate companies
            # -------------------------------------------------

            print(
                "\n===== TOP CANDIDATE COMPANIES ====="
            )

            cur.execute("""
                SELECT
                    company_name,
                    COUNT(*) AS signal_count,
                    MAX(lead_score) AS max_score,
                    STRING_AGG(
                        DISTINCT product_name,
                        ', '
                        ORDER BY product_name
                    ) AS products
                FROM lead_signals
                WHERE is_customer_candidate = TRUE
                GROUP BY company_name
                ORDER BY
                    MAX(lead_score) DESC,
                    COUNT(*) DESC,
                    company_name
                LIMIT 50
            """)

            for row in cur.fetchall():
                print(row)

        conn.commit()


if __name__ == "__main__":
    main()
