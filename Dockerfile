FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.1 /uv /usr/local/bin/uv
WORKDIR /srv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache && mkdir /data && chown 10001:10001 /data
COPY app app
COPY migrations migrations
COPY alembic.ini .
USER 10001:10001
ENV DATABASE_URL=sqlite+aiosqlite:////data/coffee.db
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
