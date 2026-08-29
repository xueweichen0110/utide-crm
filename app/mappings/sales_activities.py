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

#     "customer_wecom_record_id": "fIAVBw",
#     "contact_wecom_record_id": "f32wKo",
#     "opportunity_wecom_record_id": "fggNrZ",
#     "product_wecom_record_id": "fIGQzV",
# }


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

#     "customer_wecom_record_id": "two_way_link_records",
#     "contact_wecom_record_id": "two_way_link_records",
#     "opportunity_wecom_record_id": "two_way_link_records",
#     "product_wecom_record_id": "two_way_link_records",
# }
SALES_ACTIVITY_FIELD_MAP = {
    "activity_date": "f7G1Ru",                      # 活动日期
    "ai_summary": "fchzgM",                         # 智能总结
    "salesperson_userid": "fBG71M",                 # 销售人员
    "activity_type": "fGu66G",                      # 活动类型
    "customer_wecom_record_id": "fIAVBw",           # 客户
    "channel": "fTrcCz",                            # 渠道
    "subject": "fUOXgp",                            # 主题
    "customer_request": "fYQvuM",                        # 客户需求描述
    "demand_unit": "faIQj2",                        # 客户需求单位
    "demand_quantity_g": "fALk0G",                  # 客户需求数量
    "target_unit_price": "f3AMDA",                  # 目标单价
    "target_price_currency": "fWHj5l",              # 目标单价币种
    "is_quoted": "f83T2m",                          # 是否已报价
    "quoted_unit_price": "fiR5Wv",                  # 报价单价
    "quote_currency": "fARpIg",                     # 报价币种
    "estimated_deal_amount": "f62H6o",              # 预计成交金额
    "estimated_deal_currency": "fJ91tx",            # 预计成交金额币种
    "main_competitor": "f3SZER",                    # 主要竞争对手
    "main_obstacle": "fQ3xay",                      # 主要障碍
    "next_action": "fOg2T2",                          # 下一步行动
    "next_followup_date": "f9k7v4",                # 下一次跟进日期
    "lost_reason": "fJwgkc",                        # 输单原因
    "pause_reason": "fI22KQ",                       # 暂停原因
    "duration_minutes": "fbWN8C",                   # 耗时(分钟)
    "is_effective": "fc5Ypm",                       # 是否有效活动
    "is_sample_sent": "fALUlr",                     # 是否已送样
    "product_wecom_record_id": "fIGQzV",                   # 关联产品
    "corresponding_follow_up": "frmEyf",            # 对应跟进记录
    "related_follow_ups": "fcGiul",                 # 关联跟进
    "related_sample_requests": "fiLvx6",            # 关联样品申请
    "related_orders": "fiUZC5",                     # 关联订单
    "notes": "fr495M",                              # 备注
    "opportunity_wecom_record_id": "fggNrZ",             # 商机管理
    "contact_wecom_record_id": "f32wKo"                            # 联系人
}

SALES_ACTIVITY_FIELD_TYPES = {
    "activity_date": "date",
    "ai_summary": "text",
    "salesperson_userid": "user",
    "activity_type": "single_select",
    "customer_wecom_record_id": "two_way_link_records",
    "channel": "single_select",
    "subject": "text",
    "customer_request": "text",
    "demand_unit": "single_select",
    "demand_quantity_g": "number",
    "target_unit_price": "number",
    "target_price_currency": "single_select",
    "is_quoted": "checkbox",
    "quoted_unit_price": "number",
    "quote_currency": "single_select",
    "estimated_deal_amount": "currency",
    "estimated_deal_currency": "single_select",
    "main_competitor": "text",
    "main_obstacle": "text",
    "next_action": "text",
    "next_followup_date": "date",
    "lost_reason": "single_select",
    "pause_reason": "text",
    "duration_minutes": "number",
    "is_effective": "checkbox",
    "is_sample_sent": "checkbox",
    "product_wecom_record_id": "two_way_link_records",
    "corresponding_follow_up": "text",
    "related_follow_ups": "two_way_link_records",
    "related_sample_requests": "two_way_link_records",
    "related_orders": "two_way_link_records",
    "notes": "text",
    "opportunity_wecom_record_id": "two_way_link_records",
    "contact_wecom_record_id": "two_way_link_records"
}