"""Closed-loop test for the generic SmartSheet client: schema -> add -> query -> update.

Uses only the test sheet from .env.mail-test. Leaves the test row behind for
manual inspection; delete it in the doc UI when done.
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import dotenv_values

from app.wecom_client import (
    add_smartsheet_record,
    list_smartsheet_fields,
    list_smartsheet_sheets,
    query_smartsheet_records,
    update_smartsheet_record,
)

config = dotenv_values(str(PROJECT_ROOT / ".env.mail-test"))
creds = dict(
    corp_id=config["WECOM_CORP_ID"],
    corp_secret=config["WECOM_SMARTSHEET_CORP_SECRET"],
)
doc_id = config["WECOM_TEST_DOC_ID"]
sheet_id = config["WECOM_TEST_SHEET_ID"]

stamp = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")
marker = f"[roundtrip {stamp}]"

sheets = list_smartsheet_sheets(**creds, doc_id=doc_id)
print(f"子表数量：{len(sheets)}")
for s in sheets:
    print(f"  - {s.get('sheet_id')}  {s.get('title')}")

fields = list_smartsheet_fields(**creds, doc_id=doc_id, sheet_id=sheet_id)
titles = {f.get("field_title"): f.get("field_type") for f in fields}
print(f"字段：{list(titles)}")

text_fields = [t for t, ty in titles.items() if ty == "FIELD_TYPE_TEXT"]
if not text_fields:
    raise SystemExit("测试表没有文本字段，无法做闭环测试")
target = text_fields[0]

record_id = add_smartsheet_record(
    **creds, doc_id=doc_id, sheet_id=sheet_id, values={target: f"{marker} 初始值"})
print(f"新增记录：record_id={record_id}")

hits = query_smartsheet_records(
    **creds, doc_id=doc_id, sheet_id=sheet_id,
    field_id=target, expected_value=f"{marker} 初始值")
assert len(hits) == 1, f"查询应命中 1 条，实际 {len(hits)}"
print("查询验证：命中 1 条")

update_smartsheet_record(
    **creds, doc_id=doc_id, sheet_id=sheet_id,
    record_id=record_id, values={target: f"{marker} 已更新"})
hits = query_smartsheet_records(
    **creds, doc_id=doc_id, sheet_id=sheet_id,
    field_id=target, expected_value=f"{marker} 已更新")
assert len(hits) == 1, f"更新后查询应命中 1 条，实际 {len(hits)}"
print("更新验证：命中 1 条")
print(f"闭环测试通过。测试行「{marker}」保留在表中，请在文档里人工删除。")