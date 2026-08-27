#这里的映射指的是智能表格中字段ID和数据库中字段的匹配和对应
CUSTOMER_FIELD_MAP = {
    "customer_name": "f1r1PC",
    "country_region": "f3tCcU",
    "state": "fTbE8q",
    "source": "f7GD67",
    "notes": "fWkrg2",
    "salesperson_userid": "f8eZqC",
}

CUSTOMER_FIELD_TYPES = {
    "customer_name": "text",
    "country": "text",
    "state": "text",
    "source": "single_select",
    "notes": "text",
    "salesperson_userid": "user",
}