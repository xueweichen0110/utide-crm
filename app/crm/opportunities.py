"""Existing opportunities write logic; caller owns authorization and transaction."""


def write_opportunity(cur, data, customer_id, contact_id):
    opportunity_id = None
    opportunity_created = False

    if (
        data.opportunity
        and data.opportunity.should_create_or_update
    ):
        from app.crm.relations import require_customer_links
        require_customer_links(cur,customer_id,contact_id)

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
            require_customer_links(cur,customer_id,opportunity_id=opportunity_id)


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
    return opportunity_id, opportunity_created
