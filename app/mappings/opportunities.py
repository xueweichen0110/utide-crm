# OPPORTUNITY_FIELD_MAP = {
#     "stage": "fqGWDG",
#     "expected_quantity_g": "fucfZ3",
#     "purchase_frequency": "fSemKb",
#     "decision_maker": "faqjkI",
#     "customer_need": "fdXrCU",
#     "core_concern": "fBUgQQ",
#     "next_action": "fO7WEp",
#     "expected_close_cycle": "fHPaEC",
#     "salesperson_userid": "fpImpg",
#     # 企业微信关联字段
#     "customer_wecom_record_id": "fYUPqT",
#     "decision_maker_wecom_record_id": "fQUxF1",
#     "product_wecom_record_id": "fBQaa6",
# }


# OPPORTUNITY_FIELD_TYPES = {
#     "stage": "text",
#     "expected_quantity_g": "number",
#     "purchase_frequency": "text",
#     "decision_maker": "text",
#     "customer_need": "text",
#     "core_concern": "text",
#     "next_action": "text",
#     "expected_close_cycle": "text",
#     "salesperson_userid": "user",

#     "customer_wecom_record_id": "two_way_link_records",
#     "decision_maker_wecom_record_id": "two_way_link_records",
#     "product_wecom_record_id": "two_way_link_records"
# }
OPPORTUNITY_FIELD_MAP = {
    "salesperson_userid": "fpImpg",                # 销售
    "stage": "fqGWDG",                 # 商机阶段
    "customer_wecom_record_id": "fYUPqT",                          # 客户
    "customer_supply_chain_role": "faqjkI",        # 客户供应链角色
    "product_wecom_record_id": "fBQaa6",                           # 产品
    "purchase_source": "fjGlD8",                   # 采购来源
    "customer_need": "fdXrCU",              # 换商条件
    "purchase_specifications": "fIUlWc",           # 采购规格
    "purchase_frequency": "fSemKb",                # 采购频次
    "expected_quantity_g": "fucfZ3",                  # 预估体量
    "unit": "f0lMV5",                              # 单位
    "core_quality_kpi": "fzsL9j",                  # 核心质量考核指标
    "decision_maker_wecom_record_id": "fQUxF1",                # 精准采购决策人
    "next_action": "fO7WEp",                         # 下一步推进动作
    "core_concern": "fBUgQQ",            # 客户核心顾虑
    "expected_close_cycle": "fHPaEC",               # 预计成交周期
    "related_sales_activities": "fgcZ4V"           # 关联销售活动
}

OPPORTUNITY_FIELD_TYPES = {
    "salesperson_userid": "user",
    "stage": "text",
    "customer_wecom_record_id": "two_way_link_records",
    "customer_supply_chain_role": "text",
    "product_wecom_record_id": "two_way_link_records",
    "purchase_source": "text",
    "customer_need": "text",
    "purchase_specifications": "text",
    "purchase_frequency": "text",
    "expected_quantity_g": "number",
    "unit": "text",
    "core_quality_kpi": "text",
    "decision_maker_wecom_record_id": "two_way_link_records",
    "next_action": "text",
    "core_concern": "text",
    "expected_close_cycle": "text",
    "related_sales_activities": "two_way_link_records"
}