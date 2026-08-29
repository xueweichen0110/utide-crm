# CONTACT_FIELD_MAP = {
#     "contact_name": "fCtrYd",
#     "position": "fFZr6P",
#     "department": "fFZruD",
#     "email": "fKcQEz",
#     "phone": "fMafje",
#     "salesperson_userid": "fTfvzO",
#     # 企业微信 Contacts 表中的“客户”关联字段
#     "customer_wecom_record_id": "f4DIKw",
# }


# CONTACT_FIELD_TYPES = {
#     "contact_name": "text",
#     "position": "text",
#     "department": "text",
#     "salesperson_userid": "user",
#     # 先按你们工程师之前验证过的格式调整
#     "email": "url",
#     "phone": "phone",

#     # 这是重点
#     "customer_wecom_record_id": "two_way_link_records",
# }

CONTACT_FIELD_MAP = {
    "customer_wecom_record_id": "f4DIKw",                         # 客户
    "contact_name": "f7yddi",                    # 客户名称（用于自动关联）
    "name": "fCtrYd",                             # 姓名
    "position": "fFZr6P",                        # 职位
    "department": "fFZruD",                       # 部门
    "email": "fKcQEz",                            # 邮箱
    "phone": "fMafje",                            # 电话
    "whatsapp": "fNSaeN",                         # WhatsApp
    "linkedin_url": "fPHeGz",                     # LinkedIn URL
    "preferred_contact_channel": "fRb1DU",        # 首选沟通渠道
    "status": "fYHGKw",                           # 状态
    "notes": "ffRtfL",                            # 备注
    "logistics": "fjOZyQ",                        # 物流
    # "sales_activities": "flD43t",                 # 销售活动表
    "follow_ups": "fm30BG",                       # 跟进
    "sample_requests": "foKG78",                  # 样品申请表
    "linked_orders": "f15ZEo",                    # 关联订单
    "opportunities": "f0mWmV",                       # 关联商机管理
    "sales_activities": "fXtTKh",                      # 关联销售活动
    "salesperson_userid": "fTfvzO"               # 销售ID
}

CONTACT_FIELD_TYPES = {
    "customer_wecom_record_id": "two_way_link_records",
    "contact_name": "text",
    "name": "text",
    "position": "text",
    "department": "text",
    "email": "url",
    "phone": "phone",
    "whatsapp": "text",
    "linkedin_url": "url",
    "preferred_contact_channel": "single_select",
    "status": "single_select",
    "notes": "text",
    "logistics": "two_way_link_records",
    # "sales_activities": "two_way_link_records",
    "follow_ups": "two_way_link_records",
    "sample_requests": "two_way_link_records",
    "linked_orders": "two_way_link_records",
    "opportunities": "two_way_link_records",
    "sales_activities": "two_way_link_records",
    "salesperson_userid": "user",
}