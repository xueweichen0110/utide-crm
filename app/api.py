from datetime import date
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.agent.service import LocalAgentService
from app.agent.ui import AGENT_HTML
from app.db import get_connection


app = FastAPI(
    title="Utide CRM API",
    version="0.1.0"
)

local_agent = LocalAgentService()


class AgentChatInput(BaseModel):
    message: str = ""
    confirmation_token: Optional[str] = None
    actor_userid: Optional[str] = None


@app.get("/agent", response_class=HTMLResponse)
def local_agent_page():
    return AGENT_HTML


@app.post("/api/agent/chat")
def local_agent_chat(data: AgentChatInput):
    try:
        return local_agent.handle(
            data.message,
            data.confirmation_token,
            data.actor_userid,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ============================================================
# Input Models
# ============================================================

class CustomerInput(BaseModel):
    customer_name: str
    customer_type: Optional[str] = None
    country_region: Optional[str] = None
    source: Optional[str] = None

class ActorInput(BaseModel):
    wecom_userid: str
    display_name: Optional[str] = None

class ContactInput(BaseModel):
    contact_name: str
    position: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


class ActivityInput(BaseModel):
    activity_type: Optional[str] = None
    channel: Optional[str] = None

    raw_text: str
    ai_summary: Optional[str] = None

    product_name: Optional[str] = None
    subject: Optional[str] = None

    customer_request: Optional[str] = None

    demand_quantity_g: Optional[float] = None
    demand_unit: Optional[str] = None

    target_unit_price: Optional[float] = None
    target_price_currency: Optional[str] = None

    is_quoted: Optional[bool] = None
    quoted_unit_price: Optional[float] = None
    quote_currency: Optional[str] = None

    estimated_deal_amount: Optional[float] = None
    estimated_deal_currency: Optional[str] = None

    main_competitor: Optional[str] = None
    main_obstacle: Optional[str] = None

    next_action: Optional[str] = None
    next_followup_date: Optional[date] = None

    lost_reason: Optional[str] = None
    pause_reason: Optional[str] = None

    duration_minutes: Optional[int] = None
    is_effective: Optional[bool] = None
    is_sample_sent: Optional[bool] = None

    notes: Optional[str] = None

    salesperson: Optional[str] = None


class OpportunityInput(BaseModel):
    should_create_or_update: bool = False

    product_name: Optional[str] = None
    stage: Optional[str] = None
    expected_quantity_g: Optional[float] = None
    purchase_frequency: Optional[str] = None

    customer_supply_chain_role: Optional[str] = None
    purchase_source: Optional[str] = None
    purchase_specifications: Optional[str] = None
    unit: Optional[str] = None
    core_quality_kpi: Optional[str] = None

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
# CRM Search - Customers
# ============================================================

@app.get("/api/customers/search")
def search_customers(
    q: str,
    limit: int = 10,
):
    q = q.strip()

    if not q:
        return {
            "results": [],
            "count": 0,
        }

    limit = max(1, min(limit, 20))

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        id,
                        db_customer_code,
                        customer_name,
                        customer_type,
                        country_region,
                        state,
                        city,
                        source,
                        status,
                        customer_rating,
                        salesperson_userid,
                        salesperson_name,
                        wecom_record_id
                    FROM customers
                    WHERE
                        LOWER(customer_name)
                        LIKE LOWER(%s)
                    ORDER BY
                        CASE
                            WHEN LOWER(customer_name)
                                 = LOWER(%s)
                            THEN 0
                            ELSE 1
                        END,
                        customer_name
                    LIMIT %s
                    """,
                    (
                        f"%{q}%",
                        q,
                        limit,
                    ),
                )

                rows = cur.fetchall()

        results = []

        for row in rows:
            results.append(
                {
                    "id": row[0],
                    "db_customer_code": row[1],
                    "customer_name": row[2],
                    "customer_type": row[3],
                    "country_region": row[4],
                    "state": row[5],
                    "city": row[6],
                    "source": row[7],
                    "status": row[8],
                    "customer_rating": row[9],
                    "salesperson_userid": row[10],
                    "salesperson_name": row[11],
                    "wecom_record_id": row[12],
                }
            )

        return {
            "results": results,
            "count": len(results),
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc),
        )
# ============================================================
# CRM Search - Contacts
# ============================================================

@app.get("/api/contacts/search")
def search_contacts(
    q: str,
    customer_name: Optional[str] = None,
    limit: int = 10,
):
    q = q.strip()

    if not q:
        return {
            "results": [],
            "count": 0,
        }

    limit = max(1, min(limit, 20))

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:

                params = [
                    f"%{q}%",
                    f"%{q}%",
                    f"%{q}%",
                    f"%{q}%",
                ]

                customer_filter = ""

                if customer_name:
                    customer_filter = """
                        AND LOWER(cu.customer_name)
                            LIKE LOWER(%s)
                    """
                    params.append(
                        f"%{customer_name.strip()}%"
                    )

                params.append(limit)

                cur.execute(
                    f"""
                    SELECT
                        c.id,
                        c.db_contact_code,
                        c.contact_name,
                        c.position,
                        c.department,
                        c.email,
                        c.phone,
                        c.whatsapp,
                        c.linkedin_url,
                        c.preferred_contact_channel,
                        c.status,
                        c.salesperson_userid,
                        c.salesperson_name,

                        cu.id AS customer_id,
                        cu.customer_name

                    FROM contacts c

                    JOIN customers cu
                        ON c.customer_id = cu.id

                    WHERE
                        (
                            LOWER(c.contact_name)
                                LIKE LOWER(%s)

                            OR LOWER(
                                COALESCE(c.email, '')
                            )
                                LIKE LOWER(%s)

                            OR LOWER(
                                COALESCE(c.phone, '')
                            )
                                LIKE LOWER(%s)

                            OR LOWER(cu.customer_name)
                                LIKE LOWER(%s)
                        )

                        {customer_filter}

                    ORDER BY
                        CASE
                            WHEN LOWER(c.contact_name)
                                 = LOWER(%s)
                            THEN 0
                            ELSE 1
                        END,
                        c.contact_name

                    LIMIT %s
                    """,
                    (
                        *params[:-1],
                        q,
                        params[-1],
                    ),
                )

                rows = cur.fetchall()

        results = []

        for row in rows:
            results.append(
                {
                    "id": row[0],
                    "db_contact_code": row[1],
                    "contact_name": row[2],
                    "position": row[3],
                    "department": row[4],
                    "email": row[5],
                    "phone": row[6],
                    "whatsapp": row[7],
                    "linkedin_url": row[8],
                    "preferred_contact_channel": row[9],
                    "status": row[10],
                    "salesperson_userid": row[11],
                    "salesperson_name": row[12],
                    "customer_id": row[13],
                    "customer_name": row[14],
                }
            )

        return {
            "results": results,
            "count": len(results),
        }

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc),
        )
# ============================================================
# Sales Intake
# ============================================================

@app.post("/api/sales-intake")
def create_sales_intake(data: SalesIntake):

    try:
        with get_connection() as conn:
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
                    cur.execute(
                        """
                        INSERT INTO customers (
                            customer_name,
                            customer_type,
                            country_region,
                            source,
                            salesperson_userid,
                            salesperson_name,
                            sync_status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, 'pending')
                        RETURNING id
                        """,
                        (
                        data.customer.customer_name,
                        data.customer.customer_type,
                        data.customer.country_region,
                        data.customer.source,
                        data.actor.wecom_userid,
                        data.actor.display_name
                        )
                    )

                    customer_id = cur.fetchone()[0]

                    db_customer_code = f"DBCUST-{customer_id:06d}"

                    cur.execute(
                        """
                        UPDATE customers
                        SET db_customer_code = %s
                        WHERE id = %s
                        """,
                        (
                            db_customer_code,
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
                            SET db_contact_code = %s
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

                                customer_supply_chain_role =
                                    COALESCE(%s, customer_supply_chain_role),
                                purchase_source =
                                    COALESCE(%s, purchase_source),
                                purchase_specifications =
                                    COALESCE(%s, purchase_specifications),
                                unit =
                                    COALESCE(%s, unit),
                                core_quality_kpi =
                                    COALESCE(%s, core_quality_kpi),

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

                                data.opportunity.customer_supply_chain_role,
                                data.opportunity.purchase_source,
                                data.opportunity.purchase_specifications,
                                data.opportunity.unit,
                                data.opportunity.core_quality_kpi,

                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,
                                opportunity_id,
                            ),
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

                                customer_supply_chain_role,
                                purchase_source,
                                purchase_specifications,
                                unit,
                                core_quality_kpi,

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
                                %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, 'pending'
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

                                data.opportunity.customer_supply_chain_role,
                                data.opportunity.purchase_source,
                                data.opportunity.purchase_specifications,
                                data.opportunity.unit,
                                data.opportunity.core_quality_kpi,

                                data.opportunity.decision_maker,
                                data.opportunity.customer_need,
                                data.opportunity.core_concern,
                                data.opportunity.next_action,
                                data.opportunity.expected_close_cycle,

                                data.actor.wecom_userid,
                                data.actor.display_name,
                            ),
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
                # ==================================================

                cur.execute(
                    """
                    INSERT INTO sales_activities (
                        customer_id,
                        contact_id,
                        opportunity_id,

                        activity_type,
                        channel,
                        raw_text,
                        ai_summary,

                        product_name,
                        subject,

                        customer_request,
                        demand_quantity_g,
                        demand_unit,

                        target_unit_price,
                        target_price_currency,

                        is_quoted,
                        quoted_unit_price,
                        quote_currency,

                        estimated_deal_amount,
                        estimated_deal_currency,

                        main_competitor,
                        main_obstacle,

                        next_action,
                        next_followup_date,

                        lost_reason,
                        pause_reason,

                        duration_minutes,
                        is_effective,
                        is_sample_sent,

                        notes,

                        salesperson,
                        salesperson_userid,
                        salesperson_name,

                        sync_status
                    )
                    VALUES (
                        %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s,
                        %s, %s, %s,
                        %s,
                        %s, %s, %s,
                        'pending'
                    )
                    RETURNING id
                    """,
                    (
                        customer_id,
                        contact_id,
                        opportunity_id,

                        data.activity.activity_type,
                        data.activity.channel,
                        data.activity.raw_text,
                        data.activity.ai_summary,

                        data.activity.product_name,
                        data.activity.subject,

                        data.activity.customer_request,
                        data.activity.demand_quantity_g,
                        data.activity.demand_unit,

                        data.activity.target_unit_price,
                        data.activity.target_price_currency,

                        data.activity.is_quoted,
                        data.activity.quoted_unit_price,
                        data.activity.quote_currency,

                        data.activity.estimated_deal_amount,
                        data.activity.estimated_deal_currency,

                        data.activity.main_competitor,
                        data.activity.main_obstacle,

                        data.activity.next_action,
                        data.activity.next_followup_date,

                        data.activity.lost_reason,
                        data.activity.pause_reason,

                        data.activity.duration_minutes,
                        data.activity.is_effective,
                        data.activity.is_sample_sent,

                        data.activity.notes,

                        data.activity.salesperson,
                        data.actor.wecom_userid,
                        data.actor.display_name,
                    ),
                )
                activity_id = cur.fetchone()[0]

                db_activity_code = (
                    f"DBACT-{activity_id:06d}"
                )

                cur.execute(
                    """
                    UPDATE sales_activities
                    SET db_activity_code = %s
                    WHERE id = %s
                    """,
                    (
                        db_activity_code,
                        activity_id
                    )
                )

            conn.commit()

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
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )
