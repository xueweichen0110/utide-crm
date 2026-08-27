# SALES_ACTIVITY_FIELD_MAP = {
#     "activity_type": "fGu66G",
#     "channel": "fTrcCz",
#     "activity_date": "f7G1Ru",
#     "ai_summary": "fchzgM",
#     "demand_quantity_g": "fALk0G",
#     "customer_request": "fYQvuM",
#     "main_obstacle": "fQ3xay",
#     "next_action": "fOg2T2",
#     "next_followup_date": "f9k7v4",
#     "salesperson_userid": "fBG71M",
#     "is_effective": "fc5Ypm",
#
#     "customer_wecom_record_id": "fIAVBw",
#     "contact_wecom_record_id": "f32wKo",
#     "opportunity_wecom_record_id": "fggNrZ",
#     "product_wecom_record_id": "fIGQzV",
# }
#
#
# SALES_ACTIVITY_FIELD_TYPES = {
#     "activity_type": "single_select",
#     "channel": "single_select",
#     "activity_date": "date",
#     "ai_summary": "text",
#     "demand_quantity_g": "number",
#     "customer_request": "text",
#     "main_obstacle": "text",
#     "next_action": "text",
#     "next_followup_date": "date",
#     "salesperson_userid": "user",
#     "is_effective": "checkbox",
#
#     "customer_wecom_record_id": "two_way_link_records",
#     "contact_wecom_record_id": "two_way_link_records",
#     "opportunity_wecom_record_id": "two_way_link_records",
#     "product_wecom_record_id": "two_way_link_records",
# }




# ============================================================
# 销售活动字段映射 (Sales Activity)
# 数据库字段 → 企业微信智能表格字段ID
# ============================================================
#
SALES_ACTIVITY_FIELD_MAP = {
    # ---- 基础信息 ----
    "activity_type": "fGu66G",               # 活动类型
    "channel": "fTrcCz",                     # 渠道
    "activity_date": "f7G1Ru",               # 活动日期
    "ai_summary": "fchzgM",                  # 智能总结
    "subject": "fUOXgp",                     # 主题

    # ---- 客户需求 ----
    "demand_quantity": "fALk0G",             # 客户需求数量
    "demand_unit": "faIQj2",                 # 客户需求单位
    "customer_request": "fYQvuM",            # 客户需求描述

    # ---- 报价相关 ----
    "target_unit_price": "f3AMDA",           # 目标单价
    "target_currency": "fWHj5l",             # 目标单价币种
    "is_quoted": "f83T2m",                   # 是否已报价
    "quote_price": "fiR5Wv",                 # 报价单价
    "quote_currency": "fARpIg",              # 报价币种
    "expected_order_amount": "f62H6o",       # 预计成交金额
    "expected_order_currency": "fJ91tx",     # 预计成交金额币种

    # ---- 竞争与障碍 ----
    "main_competitor": "f3SZER",             # 主要竞争对手
    "main_obstacle": "fQ3xay",               # 主要障碍

    # ---- 下一步与跟进 ----
    "next_action": "fOg2T2",                 # 下一步行动
    "next_followup_date": "f9k7v4",          # 下一次跟进日期

    # ---- 结果与状态 ----
    "lost_reason": "fJwgkc",                 # 输单原因
    "pause_reason": "fI22KQ",                # 暂停原因
    "duration_minutes": "fbWN8C",            # 耗时(分钟)
    "is_effective": "fc5Ypm",                # 是否有效活动

    # ---- 样品与产品 ----
    "is_sample_sent": "fALUlr",              # 是否已送样
    "related_product": "fIGQzV",             # 关联产品

    # ---- 关联记录 ----
    "followup_record": "frmEyf",             # 对应跟进记录
    "related_followup": "fcGiul",            # 关联跟进
    "related_sample_application": "fiLvx6",  # 关联样品申请
    "related_order": "fiUZC5",               # 关联订单

    # ---- 备注 ----
    "notes": "fr495M",                       # 备注

    # ---- 关联对象（用于双向关联） ----
    "customer_wecom_record_id": "fIAVBw",    # 客户
    "contact_wecom_record_id": "f32wKo",     # 联系人
    "opportunity_wecom_record_id": "fggNrZ", # 商机管理

    # ---- 销售人员 ----
    "salesperson_userid": "fBG71M",          # 销售人员
}


# ============================================================
# 销售活动字段类型 (Sales Activity)
# 用于 build_wecom_values 中判断如何格式化数据
# ============================================================

SALES_ACTIVITY_FIELD_TYPES = {
    # ---- 基础信息 ----
    "activity_type": "single_select",
    "channel": "single_select",
    "activity_date": "date",
    "ai_summary": "text",
    "subject": "text",

    # ---- 客户需求 ----
    "demand_quantity": "number",
    "demand_unit": "single_select",
    "customer_request": "text",

    # ---- 报价相关 ----
    "target_unit_price": "number",
    "target_currency": "single_select",
    "is_quoted": "checkbox",
    "quote_price": "number",
    "quote_currency": "single_select",
    "expected_order_amount": "number",
    "expected_order_currency": "single_select",

    # ---- 竞争与障碍 ----
    "main_competitor": "text",
    "main_obstacle": "text",

    # ---- 下一步与跟进 ----
    "next_action": "text",
    "next_followup_date": "date",

    # ---- 结果与状态 ----
    "lost_reason": "single_select",
    "pause_reason": "text",
    "duration_minutes": "number",
    "is_effective": "checkbox",

    # ---- 样品与产品 ----
    "is_sample_sent": "checkbox",
    "related_product": "two_way_link_records",

    # ---- 关联记录 ----
    "followup_record": "text",
    "related_followup": "two_way_link_records",
    "related_sample_application": "two_way_link_records",
    "related_order": "two_way_link_records",

    # ---- 备注 ----
    "notes": "text",

    # ---- 关联对象 ----
    "customer_wecom_record_id": "two_way_link_records",
    "contact_wecom_record_id": "two_way_link_records",
    "opportunity_wecom_record_id": "two_way_link_records",

    # ---- 销售人员 ----
    "salesperson_userid": "user",
}