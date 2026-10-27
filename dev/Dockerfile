ARG NODE_IMAGE=node:24.19.0-bookworm-slim
ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${NODE_IMAGE} AS node
FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app PYTHON_DOTENV_DISABLED=1
WORKDIR /app
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm
COPY requirements.txt requirements-dev.txt ./
RUN python -m pip install --disable-pip-version-check --index-url https://pypi.org/simple --timeout 60 --retries 5 --no-cache-dir -r requirements-dev.txt
COPY . .
RUN npm ci --ignore-scripts --no-audit --no-fund && npm --prefix utide-crm-tools ci --ignore-scripts --no-audit --no-fund
CMD ["python", "-m", "uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
