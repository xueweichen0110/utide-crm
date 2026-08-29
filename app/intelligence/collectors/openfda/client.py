import os
from typing import Any, Dict, Optional

import requests


OPENFDA_BASE_URL = "https://api.fda.gov"


class OpenFDAError(RuntimeError):
    pass


def request_openfda(
    endpoint: str,
    search: Optional[str] = None,
    limit: int = 20,
    skip: int = 0,
) -> Dict[str, Any]:
    """
    Generic openFDA GET client.

    Example endpoint:
        /drug/drugsfda.json
        /drug/ndc.json
        /drug/label.json
    """

    params = {
        "limit": limit,
    }

    if search:
        params["search"] = search

    if skip:
        params["skip"] = skip

    api_key = os.getenv("OPENFDA_API_KEY")

    if api_key:
        params["api_key"] = api_key

    url = f"{OPENFDA_BASE_URL}{endpoint}"

    try:
        response = requests.get(
            url,
            params=params,
            timeout=30,
        )

    except requests.RequestException as exc:
        raise OpenFDAError(
            f"openFDA request failed: {exc}"
        ) from exc

    # openFDA commonly returns 404 for no matching records.
    if response.status_code == 404:
        return {
            "meta": {},
            "results": [],
        }

    if not response.ok:
        raise OpenFDAError(
            f"openFDA HTTP {response.status_code}: "
            f"{response.text[:1000]}"
        )

    try:
        return response.json()

    except ValueError as exc:
        raise OpenFDAError(
            "openFDA returned invalid JSON"
        ) from exc
