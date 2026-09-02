import os

os.environ.setdefault(
    "WECOM_LEAD_SIGNALS_MARKET_INTELLIGENCE_CODE_FIELD_ID", "code_field"
)
os.environ.setdefault("WECOM_CORP_ID", "test-corp")
os.environ.setdefault("WECOM_SMARTSHEET_CORP_SECRET", "test-secret")
os.environ.setdefault("WECOM_LEAD_SIGNALS_DOC_ID", "test-doc")
os.environ.setdefault("WECOM_LEAD_SIGNALS_SHEET_ID", "test-sheet")

from app import sync_engine
from app.wecom_client import _plain_text_cell_value


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.conn.executed.append((" ".join(sql.split()), params))
        if "SELECT wecom_record_id" in sql:
            self.conn.selected = (self.conn.current_record_id,)
    def fetchone(self):
        return self.conn.selected


class Connection:
    def __init__(self, current_record_id=None):
        self.current_record_id = current_record_id
        self.selected = None
        self.executed = []
        self.commits = 0
        self.rollbacks = 0
    def cursor(self, **_kwargs):
        return Cursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def run_case(code, matches, current_record_id=None):
    conn = Connection(current_record_id)
    signal = {"id": 1, "market_intelligence_code": code}
    sync_engine.get_pending_lead_signals = lambda _conn: [signal]
    calls = {"lookup": 0, "add": 0, "update": 0}

    def lookup(**_kwargs):
        calls["lookup"] += 1
        return matches

    def add(*_args):
        calls["add"] += 1
        return "new-record"

    def update(*_args):
        calls["update"] += 1
        return True

    sync_engine.find_smartsheet_records_by_text_field = lookup
    sync_engine.send_add_record = add
    sync_engine.send_update_record = update
    sync_engine.sync_lead_signals(conn, "https://example.invalid/webhook")
    return conn, calls


def main():
    for code in ("MI-004752", "MI-004753"):
        reused, calls = run_case(code, [f"existing-{code}"])
        assert any(f"existing-{code}" in str(params) for _, params in reused.executed)
        assert reused.commits == 1
        assert calls == {"lookup": 1, "add": 0, "update": 0}
    created, calls = run_case("MI-TEST-000", [])
    assert any("new-record" in str(params) for _, params in created.executed)
    assert calls == {"lookup": 1, "add": 1, "update": 0}
    duplicate, calls = run_case("MI-TEST-DUP", ["rec-a", "rec-b"])
    assert duplicate.rollbacks == 1
    assert any("Duplicate WeCom" in str(params) for _, params in duplicate.executed)
    assert calls == {"lookup": 1, "add": 0, "update": 0}
    updated, calls = run_case(
        "MI-TEST-UPDATE", [], current_record_id="known-record"
    )
    assert any("known-record" in str(params) for _, params in updated.executed)
    assert calls == {"lookup": 0, "add": 0, "update": 1}
    assert (
        _plain_text_cell_value([{"type": "text", "text": " MI-004752 "}])
        == "MI-004752"
    )
    print("lead signal idempotency tests passed")


if __name__ == "__main__":
    main()
