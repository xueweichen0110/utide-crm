ARG NODE_IMAGE=public.ecr.aws/docker/library/node:24.19.0-bookworm-slim
ARG PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm
FROM ${NODE_IMAGE} AS cli
ARG WECOM_CLI_VERSION=1.3.4
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
RUN npm install --prefix /opt/wecom @wecom/cli@${WECOM_CLI_VERSION} && \
    node -e "const fs=require('fs'); const p=require('path'); const pkg='@wecom/cli-linux-'+(process.arch==='x64'?'x64':'arm64'); const base=p.dirname(require.resolve(pkg+'/package.json',{paths:['/opt/wecom/node_modules/@wecom/cli']})); fs.copyFileSync(p.join(base,'bin/wecom-cli'),'/opt/wecom-cli')" && \
    chmod 755 /opt/wecom-cli && /opt/wecom-cli --version
FROM ${PYTHON_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=cli /opt/wecom-cli /usr/local/bin/wecom-cli
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY scripts ./scripts
COPY sql ./sql
COPY tests ./tests
RUN mkdir -p /app/logs
RUN wecom-cli --version
CMD ["python", "-m", "app.intelligence.runtime", "preflight"]
