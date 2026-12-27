FROM python:3.12-slim AS build
WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.13.6
COPY pyproject.toml uv.lock LICENSE README.md ./
RUN uv sync --frozen --no-dev --all-extras --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev --all-extras --no-editable

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /app/LICENSE /app/LICENSE
COPY --from=build /app/.venv /app/.venv
# Empty named volumes inherit these subdirectories on first use.
RUN groupadd -g 10001 collector && useradd -m -u 10001 -g collector collector \
    && install -d -o collector -g collector -m 0700 /state/private /history/private
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["portal-api"]
