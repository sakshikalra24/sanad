# One recipe for every Python service:
#   docker build -f deploy/docker/service.Dockerfile --build-arg SERVICE=review .
ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE} AS build
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
ARG SERVICE
# Dependencies change less often than code, so they get their own cached layer.
COPY pyproject.toml uv.lock ./
COPY libs/common/pyproject.toml libs/common/
COPY services/identity/pyproject.toml services/identity/
COPY services/gateway/pyproject.toml services/gateway/
COPY services/review/pyproject.toml services/review/
RUN uv sync --frozen --no-dev --no-install-workspace --package sanad-${SERVICE}
COPY libs libs
COPY services/${SERVICE} services/${SERVICE}
RUN uv sync --frozen --no-dev --no-editable --package sanad-${SERVICE}

FROM ${PYTHON_IMAGE}
ARG SERVICE
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 SERVICE=${SERVICE}
RUN useradd --uid 10001 --no-create-home app
COPY --from=build /opt/venv /opt/venv
COPY services/${SERVICE}/migrations /app/migrations
WORKDIR /app
USER 10001
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn sanad_${SERVICE}.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
