import os
from dotenv import load_dotenv

from app.db import get_connection
from app.sync_engine import (
    sync_customers,
    sync_contacts,
    sync_opportunities,
    sync_sales_activities,
    sync_lead_signals,
    sync_intelligence_runs,
    sync_lead_screening_results,
    sync_fda_503b_facilities,
)

load_dotenv()

CUSTOMERS_WEBHOOK_URL = os.getenv(
    "WECOM_CUSTOMERS_WEBHOOK_URL"
)

CONTACTS_WEBHOOK_URL = os.getenv(
    "WECOM_CONTACTS_WEBHOOK_URL"
)

OPPORTUNITIES_WEBHOOK_URL = os.getenv(
    "WECOM_OPPORTUNITIES_WEBHOOK_URL"
)

SALES_ACTIVITIES_WEBHOOK_URL = os.getenv(
    "WECOM_SALES_ACTIVITIES_WEBHOOK_URL"
)

LEAD_SIGNALS_WEBHOOK_URL = os.getenv(
    "WECOM_LEAD_SIGNALS_WEBHOOK_URL"
)

INTELLIGENCE_RUNS_WEBHOOK_URL = os.getenv(
    "WECOM_INTELLIGENCE_RUNS_WEBHOOK_URL"
)

LEAD_SCREENING_RESULTS_WEBHOOK_URL = os.getenv(
    "WECOM_LEAD_SCREENING_RESULTS_WEBHOOK_URL"
)

FDA_503B_WEBHOOK_URL = os.getenv(
    "WECOM_FDA_503B_WEBHOOK_URL"
)


def main():
    with get_connection() as conn:

        # 顺序非常重要：
        # Customers必须先于Contacts
        sync_customers(
            conn,
            CUSTOMERS_WEBHOOK_URL
        )

        sync_contacts(
            conn,
            CONTACTS_WEBHOOK_URL
        )

        sync_opportunities(
            conn,
            OPPORTUNITIES_WEBHOOK_URL
        )
        
        sync_sales_activities(
            conn,
            SALES_ACTIVITIES_WEBHOOK_URL
        )

        sync_lead_signals(
            conn,
            LEAD_SIGNALS_WEBHOOK_URL
        )        

        sync_intelligence_runs(
            conn,
            INTELLIGENCE_RUNS_WEBHOOK_URL,
        )

        sync_lead_screening_results(
            conn,
            LEAD_SCREENING_RESULTS_WEBHOOK_URL,
        )

        sync_fda_503b_facilities(
            conn,
            FDA_503B_WEBHOOK_URL,
        )


if __name__ == "__main__":
    main()
