"""Wire encoders shared by the sheet-specific mappings."""


def single_select_cell(value):
    return [{'text': str(value)}]


def relation_cell(value):
    """Encode remote record IDs. Callers resolve their target before encoding."""
    values = value if isinstance(value, (list, tuple, set)) else [value]
    ids = dict.fromkeys(
        item.strip() for item in values if isinstance(item, str) and item.strip()
    )
    if any(item is not None and not isinstance(item, str) for item in values):
        raise ValueError('双向关联需要目标智能表格的 record_id')
    return [{'record_id': record_id} for record_id in ids]
