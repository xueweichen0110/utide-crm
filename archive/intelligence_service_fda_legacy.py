"""
归档模块：openFDA 采集的历史（死）实现。

来源：原 `app/intelligence/service.py` 的 `research_fda_product`（约 L47–330）。
归档原因：该实现已不再被生产链路调用，权威实现位于
`app/intelligence/repository.py` 的 `research_fda_product`（写
`intelligence_runs` 运行日志）。生产调用路径：
`scheduler_service.py` → `scripts/run_daily_intelligence.py` →
`app.intelligence.repository.research_fda_product`。

本文件仅作历史留存与对照，不参与运行。唯一旧引用者
`scripts/test_fda_service.py` 已一并移入本目录（`test_fda_service_legacy.py`）。
"""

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

from app.intelligence.repository import (
    save_lead_signal,
)


def research_fda_product(
    conn,
    product_name: str,
):
    """
    Run all configured openFDA intelligence collectors
    for one product.

    Orange Book is queried using application numbers
    discovered from Drugs@FDA.
    """

    result = {
        "product_name": product_name,
        "drugsfda": 0,
        "ndc": 0,
        "label": 0,
        "enforcement": 0,
        "shortages": 0,
        "orangebook": 0,
        "applications": [],
        "saved": 0,
        "errors": [],
    }

    #
    # 1. Drugs@FDA
    #
    try:
        data = search_drugsfda(
            product_name,
            limit=50,
        )

        signals = extract_drugsfda_signals(
            product_name,
            data,
        )

        result["drugsfda"] = len(signals)

        applications = set()

        for signal in signals:

            save_result = save_lead_signal(
                conn,
                signal,
            )

            record_id = save_result["id"]
            action = save_result["action"]

            if record_id:
                result["saved"] += 1

            source_record_id = (
                signal.get(
                    "source_record_id"
                )
            )

            if source_record_id:
                application = (
                    str(source_record_id)
                    .upper()
                    .replace("NDA", "")
                    .replace("ANDA", "")
                    .strip()
                )

                if application:
                    applications.add(
                        application
                    )

        result["applications"] = sorted(
            applications
        )

    except Exception as exc:
        result["errors"].append(
            {
                "source": "Drugs@FDA",
                "error": str(exc),
            }
        )

    #
    # 2. NDC
    #
    try:
        data = search_ndc(
            product_name,
            limit=100,
        )

        signals = extract_ndc_signals(
            product_name,
            data,
        )

        result["ndc"] = len(signals)

        for signal in signals:
            save_result = save_lead_signal(
                conn,
                signal,
            )

            record_id = save_result["id"]
            action = save_result["action"]
            if record_id:
                result["saved"] += 1

    except Exception as exc:
        result["errors"].append(
            {
                "source": "NDC",
                "error": str(exc),
            }
        )

    #
    # 3. Product Labeling
    #
    try:
        data = search_labels(
            product_name,
            limit=100,
        )

        signals = extract_label_signals(
            product_name,
            data,
        )

        result["label"] = len(signals)

        for signal in signals:

            save_result = save_lead_signal(
                conn,
                signal,
            )

            record_id = save_result["id"]
            action = save_result["action"]
            if record_id:
                result["saved"] += 1

    except Exception as exc:
        result["errors"].append(
            {
                "source": "Label",
                "error": str(exc),
            }
        )

    #
    # 4. FDA Enforcement / Recalls
    #
    try:
        data = search_enforcement(
            product_name,
            limit=100,
        )

        signals = (
            extract_enforcement_signals(
                product_name,
                data,
            )
        )

        result["enforcement"] = (
            len(signals)
        )

        for signal in signals:
            save_result = save_lead_signal(
                conn,
                signal,
            )

            record_id = save_result["id"]
            action = save_result["action"]
            if record_id:
                result["saved"] += 1

    except Exception as exc:
        result["errors"].append(
            {
                "source": "Enforcement",
                "error": str(exc),
            }
        )

    #
    # 5. Drug Shortages
    #
    try:
        data = search_shortages(
            product_name,
            limit=100,
        )

        signals = extract_shortage_signals(
            product_name,
            data,
        )

        result["shortages"] = len(signals)

        for signal in signals:
            save_result = save_lead_signal(
                conn,
                signal,
            )

            record_id = save_result["id"]
            action = save_result["action"]
            if record_id:
                result["saved"] += 1

    except Exception as exc:
        result["errors"].append(
            {
                "source": "Shortages",
                "error": str(exc),
            }
        )

    #
    # 6. Orange Book
    #
    for application in (
        result["applications"]
    ):
        try:
            data = (
                search_orangebook_by_application(
                    application,
                    limit=99,
                )
            )

            signals = (
                extract_orangebook_signals(
                    product_name,
                    data,
                )
            )

            result["orangebook"] += (
                len(signals)
            )

            for signal in signals:
                save_result = save_lead_signal(
                    conn,
                    signal,
                )

                record_id = save_result["id"]
                action = save_result["action"]
                if record_id:
                    result["saved"] += 1

        except Exception as exc:
            result["errors"].append(
                {
                    "source":
                        "OrangeBook",

                    "application":
                        application,

                    "error":
                        str(exc),
                }
            )

    return result
