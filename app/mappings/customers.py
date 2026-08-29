# CUSTOMER_FIELD_MAP = {
#     "customer_name": "f1r1PC",
#     "country": "f3tCcU",
#     "state": "fTbE8q",
#     "source": "f7GD67",
#     "notes": "fWkrg2",
#     "salesperson_userid": "f8eZqC",
# }

# CUSTOMER_FIELD_TYPES = {
#     "customer_name": "text",
#     "country": "text",
#     "state": "text",
#     "source": "single_select",
#     "notes": "text",
#     "salesperson_userid": "user",
# }

CUSTOMER_FIELD_MAP = {
    "customer_name": "f1r1PC",                      # 客户名称
    "customer_type": "f35q4A",                      # 客户类型
    "country_region": "f3tCcU",                     # 国家|地区
    "source": "f7GD67",                             # 客户来源
    "salesperson_userid": "f8eZqC",                 # 销售
    "intended_products": "fGyQDJ",                  # 意向产品
    "status": "f9351K",                             # 状态
    "expected_purchase_qty_g": "fBUbWX",      # 预计采购量(g)
    "customer_rating": "fD1nV3",                    # 客户评级
    "rating_adjustment_reason": "fSKnqr",           # 评级调整原因
    "rating_basis": "fGpoqL",                       # 评级依据
    "manager_confirmation_status": "fM9q4W",        # 负责人确认状态
    "purchase_frequency": "fTEIJO",                 # 采购频率
    "notes": "fWkrg2",                              # 备注
    "contacts": "fXIjFR",                           # 联系人
    "is_auto_assignment": "fz5jER",                 # 是否参与自动分配
    "sales_activities": "fatEdk",                   # 销售活动表
    "follow_ups": "fbs6g0",                         # 跟进
    "orders": "flP8fd",                             # 订单
    "related_sales_activities": "fh14Q5",           # 关联销售活动
    "related_samples": "f9ZFNk",                    # 关联样品
    "related_logistics": "fplxF1",                  # 关联物流
    "related_follow_ups": "f9Exzq",                 # 关联跟进
    "related_order_details": "fIDEzb",              # 关联订单明细
    "state": "fTbE8q",                              # 州|省份
    "city": "fOUO2o",                               # 城市
    "opportunities": "f0NziS"                       # 商机管理
}

CUSTOMER_FIELD_TYPES = {
    "customer_name": "text",
    "customer_type": "multiple_select",
    "country_region": "text",
    "source": "single_select",
    "salesperson_userid": "user",
    "intended_products": "two_way_link_records",
    "status": "text",
    "expected_purchase_qty_g": "number",
    "customer_rating": "single_select",
    "rating_adjustment_reason": "text",
    "rating_basis": "text",
    "manager_confirmation_status": "single_select",
    "purchase_frequency": "single_select",
    "notes": "text",
    "contacts": "two_way_link_records",
    "is_auto_assignment": "checkbox",
    "sales_activities": "two_way_link_records",
    "follow_ups": "two_way_link_records",
    "orders": "two_way_link_records",
    "related_sales_activities": "two_way_link_records",
    "related_samples": "two_way_link_records",
    "related_logistics": "two_way_link_records",
    "related_follow_ups": "two_way_link_records",
    "related_order_details": "two_way_link_records",
    "state": "text",
    "city": "text",
    "opportunities": "two_way_link_records"
}