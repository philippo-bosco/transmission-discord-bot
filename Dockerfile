# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm AS python-base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

FROM python-base AS builder
ENV POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_NO_INTERACTION=1
WORKDIR /opt/pysetup
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install "poetry==2.5.1"
COPY poetry.lock pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/pypoetry \
    poetry sync --only main --no-root && .venv/bin/python -m pip check

FROM python-base AS sources
# Archives may be extracted with umask 077. Keep code root-owned but readable.
COPY src/ /opt/src/
COPY tests/ /opt/tests/
RUN chmod -R u=rwX,go=rX /opt/src /opt/tests

FROM python-base AS runtime
ENV VIRTUAL_ENV=/opt/pysetup/.venv
ENV PATH="${VIRTUAL_ENV}/bin:${PATH}"
WORKDIR /app
RUN groupadd --gid 10001 bot && \
    useradd --no-log-init --uid 10001 --gid 10001 --home-dir /app --shell /usr/sbin/nologin bot
COPY --from=builder /opt/pysetup/.venv /opt/pysetup/.venv
COPY --from=sources /opt/src/ ./
COPY --chmod=0444 LICENSE /app/LICENSE
USER 10001:10001
# Exercise the exact runtime interpreter before tagging the image.
RUN --network=none --mount=type=bind,from=sources,source=/opt/tests,target=/tests \
    /opt/pysetup/.venv/bin/python main.py --check && \
    /opt/pysetup/.venv/bin/python -m unittest discover -s /tests
ENTRYPOINT ["/opt/pysetup/.venv/bin/python", "/app/main.py"]
