CONTACT_FIELD_MAP = {
    "contact_name": "fCtrYd",
    "position": "fFZr6P",
    "department": "fFZruD",
    "email": "fKcQEz",
    "phone": "fMafje",
    "salesperson_userid": "fTfvzO",
    # 企业微信 Contacts 表中的“客户”关联字段
    "customer_wecom_record_id": "f4DIKw",
}


CONTACT_FIELD_TYPES = {
    "contact_name": "text",
    "position": "text",
    "department": "text",
    "salesperson_userid": "user",
    # 先按你们工程师之前验证过的格式调整
    "email": "url",
    "phone": "phone",

    # 这是重点
    "customer_wecom_record_id": "two_way_link_records",
}