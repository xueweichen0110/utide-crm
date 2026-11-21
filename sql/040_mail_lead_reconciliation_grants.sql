-- The production mail worker derives these fields from authorized mail evidence.
BEGIN;

GRANT UPDATE (outreach_status, contacted_at, last_email_sent_at,
              email_reply_status, responded_at, updated_at)
    ON public.lead_screening_results TO utide_mail_app;

COMMIT;
