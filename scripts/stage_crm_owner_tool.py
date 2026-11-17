"""Stage the legacy owner field and display changes. This omits confirmation guards; do not deploy standalone."""
import argparse
from pathlib import Path


def insert_once(text, anchor, value):
    if text.count(anchor) != 1:
        raise ValueError(f"Unexpected plugin baseline near {anchor!r}")
    return text.replace(anchor, anchor + value, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exported_plugin", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    index = (args.exported_plugin / "dist/index.js").read_text(encoding="utf-8")
    renderer = (args.exported_plugin / "review-renderer.mjs").read_text(encoding="utf-8")
    if "owner_salesperson_id" not in index:
        index = insert_once(index, "const independentIntake = Type.Object({",
            "\n    owner_salesperson_id: Type.Optional(Type.String({ minLength: 1, maxLength: 255 })),")
        index = insert_once(index, "'独立CRM录入预览：",
            "CRM管理员指定销售时传 owner_salesperson_id，值为有效CRM销售编号，例如 QiGang。")
        index = insert_once(index, "'批量CRM预览：",
            "CRM管理员指定销售时，在每条 items 记录中传 owner_salesperson_id。")
    if "preview.owner_display_name" not in renderer:
        renderer = insert_once(renderer, "  if(preview.customer_id)fields.unshift({label:'客户编号',value:preview.customer_id});",
            "\n  if(preview.owner_display_name)fields.push({label:'拟负责人',value:preview.owner_display_name});")
    args.output.mkdir()
    (args.output / "dist").mkdir()
    (args.output / "dist/index.js").write_text(index, encoding="utf-8")
    (args.output / "review-renderer.mjs").write_text(renderer, encoding="utf-8")
    print("CRM_OWNER_STAGED")


if __name__ == "__main__":
    main()
