"""Existing activities write logic; caller owns authorization and transaction."""


def write_activity(cur, data, customer_id, contact_id, opportunity_id):
    from app.crm.relations import require_customer_links
    require_customer_links(cur,customer_id,contact_id,opportunity_id)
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
    return activity_id
