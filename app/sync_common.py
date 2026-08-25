def mark_sync_success(
    conn,
    table_name,
    row_id,
    wecom_record_id=None,
):
    with conn.cursor() as cur:
        if wecom_record_id:
            cur.execute(
                f"""
                UPDATE {table_name}
                SET
                    wecom_record_id = %s,
                    sync_status = 'synced',
                    last_synced_at = CURRENT_TIMESTAMP,
                    sync_error = NULL
                WHERE id = %s
                """,
                (wecom_record_id, row_id),
            )
        else:
            cur.execute(
                f"""
                UPDATE {table_name}
                SET
                    sync_status = 'synced',
                    last_synced_at = CURRENT_TIMESTAMP,
                    sync_error = NULL
                WHERE id = %s
                """,
                (row_id,),
            )

    conn.commit()


def mark_sync_failed(
    conn,
    table_name,
    row_id,
    error_message,
):
    with conn.cursor() as cur:
        cur.execute(
            f"""
            UPDATE {table_name}
            SET
                sync_status = 'failed',
                sync_error = %s
            WHERE id = %s
            """,
            (
                str(error_message)[:2000],
                row_id,
            ),
        )

    conn.commit()