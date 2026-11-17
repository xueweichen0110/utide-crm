# Build on the locally deployed API image; no Python/Node base-image pull needed.
ARG API_IMAGE=utide-dev-api:latest
FROM ${API_IMAGE}
WORKDIR /app
COPY deploy/mail-idle/requirements.txt /tmp/mail-idle-requirements.txt
COPY deploy/mail-idle/wheels/ /tmp/mail-idle-wheels/
RUN python -m pip install --disable-pip-version-check --no-index --find-links=/tmp/mail-idle-wheels --require-hashes --no-cache-dir -r /tmp/mail-idle-requirements.txt
COPY app/mail/idle.py /app/app/mail/idle.py
COPY app/mail/sales_intake.py /app/app/mail/sales_intake.py
COPY app/mail/engagement.py /app/app/mail/engagement.py
COPY app/leads/store.py /app/app/leads/store.py
COPY scripts/run_mail_sales_intake.py /app/scripts/run_mail_sales_intake.py
COPY scripts/run_mail_idle.py /app/scripts/run_mail_idle.py
COPY tests/test_mail_idle.py /app/tests/test_mail_idle.py
CMD ["python", "-m", "scripts.run_mail_idle", "--apply"]
