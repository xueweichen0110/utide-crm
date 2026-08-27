import time
from datetime import date
from typing import Optional



from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

import logging
from app.db import get_connection

logger = logging.getLogger("utide_crm.api")


app = FastAPI(
    title="Utide CRM API",
    version="0.1.0"
)


# ============================================================
# Input Models
# ============================================================


#下面都是pydantic类，主要用于openclaw传入的字符进行校验
#openclaw分析意图，将需要插入数据时，调用mcp服务，然后crm_server接受到请求后，调用插入逻辑，然后进行字符的校验
#客户输入类，
class CustomerInput(BaseModel):
    customer_name: str
    customer_type: Optional[str] = None#类型提示，字符型，如果创建对象时没有给数据，就默认为空
    country_region: Optional[str] = None
    source: Optional[str] = None


#操作人信息（企业微信 userid 和显示名称），用于记录是谁执行的录入。
class ActorInput(BaseModel):
    wecom_userid: str
    display_name: Optional[str] = None


class ContactInput(BaseModel):
    contact_name: str
    position: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None

#如果要全表的数据都能够上传到智能表格的话，这里的字段校验类里面就要包含所有的数据库里面的所有字段
#同时，要能够对数据库表中的所有字段能够插入数据的话，这里的字段也需要和数据库表中的字段匹配，才能完整的插入数据
#匹配方式
#pydantic字段校验类中的字段<--（强匹配）-->SQL语句字段映射<--(强匹配)-->数据库表格字段<--（强匹配）-->企业智能表格字段
# class ActivityInput(BaseModel):
#     activity_type: Optional[str] = None
#     channel: Optional[str] = None
#     raw_text: str
#     ai_summary: Optional[str] = None
#     product_name: Optional[str] = None
#     demand_quantity_g: Optional[float] = None
#     customer_request: Optional[str] = None
#     main_obstacle: Optional[str] = None
#     next_action: Optional[str] = None
#     next_followup_date: Optional[date] = None
#     salesperson: Optional[str] = None
#     is_effective: Optional[bool] = None


class ActivityInput(BaseModel):
    # ---- 基础信息 ----
    activity_type: Optional[str] = None          # 活动类型
    channel: Optional[str] = None                # 渠道
    activity_date: Optional[date] = None         # 活动日期
    subject: Optional[str] = None                # 主题
    ai_summary: Optional[str] = None             # AI总结

    # ---- 客户需求 ----
    demand_quantity: Optional[float] = None
    demand_unit: Optional[str] = None
    customer_request: Optional[str] = None

    # ---- 报价相关 ----
    target_unit_price: Optional[float] = None
    target_currency: Optional[str] = None
    is_quoted: Optional[bool] = None
    quote_price: Optional[float] = None
    quote_unit: Optional[str] = None
    quote_currency: Optional[str] = None
    expected_order_amount: Optional[float] = None
    expected_order_currency: Optional[str] = None

    # ---- 竞争与障碍 ----
    main_competitor: Optional[str] = None
    main_obstacle: Optional[str] = None

    # ---- 下一步与跟进 ----
    next_action: Optional[str] = None
    next_followup_date: Optional[date] = None

    # ---- 结果与状态 ----
    lost_reason: Optional[str] = None
    pause_reason: Optional[str] = None
    duration_minutes: Optional[int] = None
    is_effective: Optional[bool] = None

    # ---- 样品与产品 ----
    is_sample_sent: Optional[bool] = None
    sample_quantity_mg: Optional[float] = None
    related_product: Optional[str] = None

    # ---- 产品扩展信息 ----
    product_record_code: Optional[str] = None
    product_positioning: Optional[str] = None
    global_target_market: Optional[str] = None
    product_dev_status: Optional[str] = None
    sales_risk_note: Optional[str] = None
    us_regulatory_status: Optional[str] = None
    product_default_currency: Optional[str] = None
    regulatory_risk_level: Optional[str] = None
    product_shelf_life: Optional[int] = None

    # ---- 关联记录（描述性文本） ----
    followup_record: Optional[str] = None
    related_followup: Optional[str] = None
    related_sample_application: Optional[str] = None
    related_order: Optional[str] = None

    # ---- 关联记录ID（外键） ----
    followup_record_id: Optional[str] = None
    related_followup_id: Optional[str] = None
    related_sample_application_id: Optional[str] = None
    related_order_id: Optional[str] = None

    # ---- 累计数据 ----
    cumulative_order_qty_g: Optional[float] = None
    cumulative_order_amount: Optional[float] = None

    # ---- 团队与线索 ----
    sales_team: Optional[str] = None
    sales_team_lead: Optional[str] = None
    lead_source: Optional[str] = None

    # ---- 销售人员（三个字段同时保留） ----
    salesperson: Optional[str] = None            # 原销售姓名/ID（旧字段）
    salesperson_userid: Optional[str] = None     # 企微UserID
    salesperson_name: Optional[str] = None       # 显示名称

    # ---- 备注 ----
    notes: Optional[str] = None

    # ---- 智能表格关联记录ID ----
    customer_wecom_record_id: Optional[str] = None
    contact_wecom_record_id: Optional[str] = None
    opportunity_wecom_record_id: Optional[str] = None

    # ---- 活动自身的智能表格记录ID及同步信息 ----
    wecom_record_id: Optional[str] = None        # 活动在智能表格中的记录ID
    sync_status: Optional[str] = None            # 同步状态（若不提供，插入时默认'pending'）
    last_synced_at: Optional[str] = None         # 最后同步时间
    sync_error: Optional[str] = None             # 同步错误信息



class OpportunityInput(BaseModel):
    should_create_or_update: bool = False
    product_name: Optional[str] = None
    stage: Optional[str] = None
    expected_quantity_g: Optional[float] = None
    purchase_frequency: Optional[str] = None
    decision_maker: Optional[str] = None
    customer_need: Optional[str] = None
    core_concern: Optional[str] = None
    next_action: Optional[str] = None
    expected_close_cycle: Optional[str] = None


class SalesIntake(BaseModel):
    actor: ActorInput
    customer: CustomerInput
    contact: Optional[ContactInput] = None
    activity: ActivityInput
    opportunity: Optional[OpportunityInput] = None


# ============================================================
# Health Check
# ============================================================

@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "utide-crm-api"
    }


# ============================================================
# Sales Intake
# ============================================================

@app.post("/api/sales-intake")
def create_sales_intake(data: SalesIntake):

    try:
        with get_connection() as conn:#资源管理器
            with conn.cursor() as cur:

                # ==================================================
                # 1. CUSTOMER
                # ==================================================
                cur.execute(
                    """
                    SELECT id
                    FROM customers
                    WHERE LOWER(customer_name) = LOWER(%s)
                    LIMIT 1
                    """,
                    (data.customer.customer_name,)
                )

                row = cur.fetchone()

                if row:
                    customer_id = row[0]
                    customer_created = False

                else:
                    '''下面这个两个字段，表里面没有
                    #salesperson_userid,
                    #salesperson_name,
                    sync_status
                    'pending'  '''
                    cur.execute(
                        """
                        INSERT INTO customers (
                            customer_name,
                            customer_type,
                            country_region,
                            source,
                            sales_owner_id,
                            created_by,
                            updated_by,
                            customer_code
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                        data.customer.customer_name,
                        data.customer.customer_type,
                        data.customer.country_region,
                        data.customer.source,
                        #data.actor.wecom_userid,
                        #data.actor.display_name
                        data.actor.wecom_userid,
                        data.actor.wecom_userid,
                        data.actor.wecom_userid,
                        'PENDING'
                        )
                    )
                    print("进入客户数据插入了")
                    customer_id = cur.fetchone()[0]

                    db_customer_code = f"DBCUST-{customer_id:06d}"

                    cur.execute(
                        """
                        UPDATE customers
                        SET customer_code = %s
                        WHERE id = %s
                        """,
                        (
                            #db_customer_code,
                            f"DBCUST-{customer_id:06d}",
                            customer_id
                        )
                    )

                    customer_created = True

                # ==================================================
                # 2. CONTACT
                # ==================================================

                contact_id = None
                contact_created = False

                if data.contact:

                    existing_contact = None

                    if data.contact.email:
                        cur.execute(
                            """
                            SELECT id
                            FROM contacts
                            WHERE LOWER(email) = LOWER(%s)
                            LIMIT 1
                            """,
                            (data.contact.email,)
                        )

                        existing_contact = cur.fetchone()

                    if not existing_contact:
                        cur.execute(
                            """
                            SELECT id
                            FROM contacts
                            WHERE
                                customer_id = %s
                                AND LOWER(contact_name) = LOWER(%s)
                            LIMIT 1
                            """,
                            (
                                customer_id,
                                data.contact.contact_name
                            )
                        )

                        existing_contact = cur.fetchone()

                    if existing_contact:
                        contact_id = existing_contact[0]

                    else:
                        cur.execute(
                            """
                            INSERT INTO contacts (
                                customer_id,
                                contact_name,
                                position,
                                department,
                                email,
                                phone,
                                salesperson_userid,
                                salesperson_name,
                                sync_status
                            )
                            VALUES (
                                %s, %s, %s, %s, %s, %s,
                                %s, %s, 'pending'
                            )
                            RETURNING id
                            """,
                            (
                                customer_id,
                                data.contact.contact_name,
                                data.contact.position,
                                data.contact.department,
                                data.contact.email,
                                data.contact.phone,
                                data.actor.wecom_userid,
                                data.actor.display_name
                            )
                        )

                        contact_id = cur.fetchone()[0]

                        db_contact_code = f"DBCONT-{contact_id:06d}"

                        cur.execute(
                            """
                            UPDATE contacts
                            SET contact_code = %s
                            WHERE id = %s
                            """,
                            (
                                db_contact_code,
                                contact_id
                            )
                        )

                        contact_created = True

                # ==================================================
                # 3. OPPORTUNITY
                # ==================================================

                opportunity_id = None
                opportunity_created = False

                if (
                    data.opportunity
                    and data.opportunity.should_create_or_update
                ):

                    cur.execute(
                        """
                        SELECT id
                        FROM opportunities
                        WHERE
                            customer_id = %s
                            AND LOWER(COALESCE(product_name, ''))
                                = LOWER(COALESCE(%s, ''))
                            AND status = 'open'
                        LIMIT 1
                        """,
                        (
                            customer_id,
                            data.opportunity.product_name
                        )
                    )

                    existing_opportunity = cur.fetchone()

                    if existing_opportunity:
                        opportunity_id = existing_opportunity[0]

                        cur.execute(
                            """
                            UPDATE opportunities
                            SET
                                contact_id = COALESCE(%s, contact_id),
                                stage = COALESCE(%s, stage),
                                expected_quantity_g =
                                    COALESCE(%s, expected_quantity_g),
                                purchase_frequency =
                                    COALESCE(%s, purchase_frequency),
                                decision_maker =
                                    COALESCE(%s, decision_maker),
                                customer_need =
                                    COALESCE(%s, customer_need),
                                core_concern =
                                    COALESCE(%s, core_concern),
                                next_action =
                                    COALESCE(%s, next_action),
                                expected_close_cycle =
                                    COALESCE(%s, expected_close_cycle),
                                sync_status = 'pending',
                                updated_at = CURRENT_TIMESTAMP
                            WHERE id = %s
                            """,
                            (
                                contact_id,
                                data.opportunity.stage,
                                data.opportunity.expected_quantity_g,
                                data.opportunity.purchase_frequency,
                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,
                                opportunity_id
                            )
                        )

                    else:
                        cur.execute(
                            """
                            INSERT INTO opportunities (
                                customer_id,
                                contact_id,
                                product_name,
                                stage,
                                expected_quantity_g,
                                purchase_frequency,
                                decision_maker,
                                customer_need,
                                core_concern,
                                next_action,
                                expected_close_cycle,
                                salesperson_userid,
                                salesperson_name,
                                sync_status
                            )
                            VALUES (
                                %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, %s,'pending'
                            )
                            RETURNING id
                            """,
                            (
                                customer_id,
                                contact_id,
                                data.opportunity.product_name,
                                data.opportunity.stage,
                                data.opportunity.expected_quantity_g,
                                data.opportunity.purchase_frequency,
                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,
                                data.actor.wecom_userid,
                                data.actor.display_name
                            )
                        )

                        opportunity_id = cur.fetchone()[0]

                        db_opportunity_code = (
                            f"DBOPP-{opportunity_id:06d}"
                        )

                        cur.execute(
                            """
                            UPDATE opportunities
                            SET db_opportunity_code = %s
                            WHERE id = %s
                            """,
                            (
                                db_opportunity_code,
                                opportunity_id
                            )
                        )

                        opportunity_created = True

                # ==================================================
                # 4. SALES ACTIVITY
                # 4. SALES ACTIVITY（完整字段插入）
                # ==================================================
                print("### 接收到活动数据（完整字段）:")
                print(f"  customer_id              = {customer_id}")
                print(f"  contact_id               = {contact_id}")
                print(f"  opportunity_id           = {opportunity_id}")
                print(f"  activity_type            = {data.activity.activity_type}")
                print(f"  channel                  = {data.activity.channel}")
                print(f"  activity_date            = {data.activity.activity_date}")
                print(f"  ai_summary               = {data.activity.ai_summary}")
                print(f"  subject                  = {data.activity.subject}")
                print(f"  demand_quantity          = {data.activity.demand_quantity}")
                print(f"  demand_unit              = {data.activity.demand_unit}")
                print(f"  customer_request         = {data.activity.customer_request}")
                print(f"  target_unit_price        = {data.activity.target_unit_price}")
                print(f"  target_currency          = {data.activity.target_currency}")
                print(f"  is_quoted                = {data.activity.is_quoted}")
                print(f"  quote_price              = {data.activity.quote_price}")
                print(f"  quote_unit               = {data.activity.quote_unit}")
                print(f"  quote_currency           = {data.activity.quote_currency}")
                print(f"  expected_order_amount    = {data.activity.expected_order_amount}")
                print(f"  expected_order_currency  = {data.activity.expected_order_currency}")
                print(f"  main_competitor          = {data.activity.main_competitor}")
                print(f"  main_obstacle            = {data.activity.main_obstacle}")
                print(f"  next_action              = {data.activity.next_action}")
                print(f"  next_followup_date       = {data.activity.next_followup_date}")
                print(f"  lost_reason              = {data.activity.lost_reason}")
                print(f"  pause_reason             = {data.activity.pause_reason}")
                print(f"  duration_minutes         = {data.activity.duration_minutes}")
                print(f"  is_effective             = {data.activity.is_effective}")
                print(f"  is_sample_sent           = {data.activity.is_sample_sent}")
                print(f"  sample_quantity_mg       = {data.activity.sample_quantity_mg}")
                print(f"  related_product          = {data.activity.related_product}")
                print(f"  product_record_code      = {data.activity.product_record_code}")
                print(f"  product_positioning      = {data.activity.product_positioning}")
                print(f"  global_target_market     = {data.activity.global_target_market}")
                print(f"  product_dev_status       = {data.activity.product_dev_status}")
                print(f"  sales_risk_note          = {data.activity.sales_risk_note}")
                print(f"  us_regulatory_status     = {data.activity.us_regulatory_status}")
                print(f"  product_default_currency = {data.activity.product_default_currency}")
                print(f"  regulatory_risk_level    = {data.activity.regulatory_risk_level}")
                print(f"  product_shelf_life       = {data.activity.product_shelf_life}")
                print(f"  followup_record          = {data.activity.followup_record}")
                print(f"  related_followup         = {data.activity.related_followup}")
                print(f"  related_sample_application = {data.activity.related_sample_application}")
                print(f"  related_order            = {data.activity.related_order}")
                print(f"  followup_record_id       = {data.activity.followup_record_id}")
                print(f"  related_followup_id      = {data.activity.related_followup_id}")
                print(f"  related_sample_application_id = {data.activity.related_sample_application_id}")
                print(f"  related_order_id         = {data.activity.related_order_id}")
                print(f"  cumulative_order_qty_g   = {data.activity.cumulative_order_qty_g}")
                print(f"  cumulative_order_amount  = {data.activity.cumulative_order_amount}")
                print(f"  notes                    = {data.activity.notes}")
                print(f"  customer_wecom_record_id = {data.activity.customer_wecom_record_id}")
                print(f"  contact_wecom_record_id  = {data.activity.contact_wecom_record_id}")
                print(f"  opportunity_wecom_record_id = {data.activity.opportunity_wecom_record_id}")
                print(f"  salesperson              = {data.activity.salesperson}")
                print(f"  salesperson_userid       = {data.activity.salesperson_userid}")
                print(f"  salesperson_name         = {data.activity.salesperson_name}")
                print(f"  sales_team               = {data.activity.sales_team}")
                print(f"  sales_team_lead          = {data.activity.sales_team_lead}")
                print(f"  lead_source              = {data.activity.lead_source}")
                print(f"  wecom_record_id          = {data.activity.wecom_record_id}")
                print(f"  sync_status              = {data.activity.sync_status}")
                print(f"  last_synced_at           = {data.activity.last_synced_at}")
                print(f"  sync_error               = {data.activity.sync_error}")
                print(f"  actor_userid             = {data.actor.wecom_userid}")

                cur.execute(
                    """
                    INSERT INTO sales_activities (customer_id,
                                                  contact_id,
                                                  opportunity_id,
                                                  activity_type,
                                                  channel,
                                                  activity_date,
                                                  ai_summary,
                                                  subject,
                                                  demand_quantity,
                                                  demand_unit,
                                                  customer_requirement,
                                                  target_unit_price,
                                                  target_currency,
                                                  is_quoted,
                                                  quote_price,
                                                  quote_unit,
                                                  quote_currency,
                                                  expected_order_amount,
                                                  expected_order_currency,
                                                  main_competitor,
                                                  main_obstacle,
                                                  next_action,
                                                  next_followup_date,
                                                  lost_reason,
                                                  pause_reason,
                                                  duration_minutes,
                                                  is_effective,
                                                  is_sample_sent,
                                                  sample_quantity_mg,
                                                  related_product,
                                                  product_record_code,
                                                  product_positioning,
                                                  global_target_market,
                                                  product_dev_status,
                                                  sales_risk_note,
                                                  us_regulatory_status,
                                                  product_default_currency,
                                                  regulatory_risk_level,
                                                  product_shelf_life,
                                                  followup_record,
                                                  related_followup,
                                                  related_sample_application,
                                                  related_order,
                                                  followup_record_id,
                                                  related_followup_id,
                                                  related_sample_application_id,
                                                  related_order_id,
                                                  cumulative_order_qty_g,
                                                  cumulative_order_amount,
                                                  notes,
                                                  customer_wecom_record_id,
                                                  contact_wecom_record_id,
                                                  opportunity_wecom_record_id,
                                                  salesperson,
                                                  salesperson_userid,
                                                  salesperson_name,
                                                  sales_team,
                                                  sales_team_lead,
                                                  lead_source,
                                                  wecom_record_id,
                                                  last_synced_at,
                                                  sync_error,
                                                  created_by,
                                                  updated_by,
                                                  sync_status)
                    VALUES (%s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, 'pending') RETURNING id
                    """,
                    (
                        customer_id,
                        contact_id,
                        opportunity_id,
                        data.activity.activity_type,
                        data.activity.channel,
                        data.activity.activity_date,
                        data.activity.ai_summary,
                        data.activity.subject,
                        data.activity.demand_quantity,
                        data.activity.demand_unit,
                        data.activity.customer_request,
                        data.activity.target_unit_price,
                        data.activity.target_currency,
                        data.activity.is_quoted,
                        data.activity.quote_price,
                        data.activity.quote_unit,
                        data.activity.quote_currency,
                        data.activity.expected_order_amount,
                        data.activity.expected_order_currency,
                        data.activity.main_competitor,
                        data.activity.main_obstacle,
                        data.activity.next_action,
                        data.activity.next_followup_date,
                        data.activity.lost_reason,
                        data.activity.pause_reason,
                        data.activity.duration_minutes,
                        data.activity.is_effective,
                        data.activity.is_sample_sent,
                        data.activity.sample_quantity_mg,
                        data.activity.related_product,
                        data.activity.product_record_code,
                        data.activity.product_positioning,
                        data.activity.global_target_market,
                        data.activity.product_dev_status,
                        data.activity.sales_risk_note,
                        data.activity.us_regulatory_status,
                        data.activity.product_default_currency,
                        data.activity.regulatory_risk_level,
                        data.activity.product_shelf_life,
                        data.activity.followup_record,
                        data.activity.related_followup,
                        data.activity.related_sample_application,
                        data.activity.related_order,
                        data.activity.followup_record_id,
                        data.activity.related_followup_id,
                        data.activity.related_sample_application_id,
                        data.activity.related_order_id,
                        data.activity.cumulative_order_qty_g,
                        data.activity.cumulative_order_amount,
                        data.activity.notes,
                        data.activity.customer_wecom_record_id,
                        data.activity.contact_wecom_record_id,
                        data.activity.opportunity_wecom_record_id,
                        data.activity.salesperson,
                        data.activity.salesperson_userid,
                        data.activity.salesperson_name,
                        data.activity.sales_team,
                        data.activity.sales_team_lead,
                        data.activity.lead_source,
                        data.activity.wecom_record_id,
                        data.activity.last_synced_at,
                        data.activity.sync_error,
                        data.actor.wecom_userid,  # created_by
                        data.actor.wecom_userid,  # updated_by
                    )
                )
                activity_id = cur.fetchone()[0]
                db_activity_code = f"DBACT-{activity_id:06d}"
                cur.execute(
                    "UPDATE sales_activities SET activity_code = %s WHERE id = %s",
                    (db_activity_code, activity_id)
                )
                print(f"销售活动插入成功，ID: {activity_id}, 编号: {db_activity_code}")

                # 提交事务（原有代码中的 conn.commit() 保持不变）
                # ==================================================
                #     # 提交事务
                #     # ==================================================
                conn.commit()
                print("事务已提交")


        return {
            "status": "success",

            "customer": {
                "id": customer_id,
                "created": customer_created
            },

            "contact": {
                "id": contact_id,
                "created": contact_created
            } if data.contact else None,

            "opportunity": {
                "id": opportunity_id,
                "created": opportunity_created
            } if data.opportunity else None,

            "activity": {
                "id": activity_id,
                "created": True
            }
        }

    except Exception as e:
        logger.exception("sales-intake failed")
        raise HTTPException(
            status_code=500,
            detail="Internal server error"
        )
