FROM python:3.12.11-slim AS builder

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY pyproject.toml requirements.lock.txt ./
COPY src ./src
# pip vendors msgpack and setuptools, but no package installer or build
# backend is needed in the production virtual environment.
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --constraint requirements.lock.txt . \
    && python -m pip uninstall --yes setuptools wheel pip

FROM python:3.12.11-slim AS runtime

ARG APP_MODULE=oilcode.api_app:app
ENV APP_MODULE="${APP_MODULE}" \
    PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# Remove the base image's pip and its vendored Python packages. The application
# is installed in the builder stage and is immutable here.
RUN apt-get update \
    && apt-get upgrade --yes \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes setuptools wheel pip \
    && groupadd --system --gid 10001 oilcode \
    && useradd --system --uid 10001 --gid oilcode --home-dir /nonexistent oilcode
COPY --from=builder /opt/venv /opt/venv

USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn \"$APP_MODULE\" --host 0.0.0.0 --port \"$PORT\" --no-access-log"]
