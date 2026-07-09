# syntax=docker/dockerfile:1

# -----------------------------------------------------------------------------
# Builder stage
#
# Installs locked third-party dependencies with uv, then copies the app
# source. Kept separate from the runtime stage so the final image never
# contains uv itself, the uv/pip cache, or dev-only tooling (pytest, ruff,
# etc. from the `dev` optional-dependency group are never installed here).
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS builder

# Install the official static uv binary — no extra `pip install uv` layer,
# no network fetch of a Python installer script.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# uv tuning for reproducible, container-friendly builds:
# - UV_PYTHON_DOWNLOADS=0: use the base image's system Python instead of
#   letting uv download its own interpreter.
# - UV_COMPILE_BYTECODE=1: precompile .pyc files for faster cold starts.
# - UV_LINK_MODE=copy: avoid hardlink errors when the uv cache mount lives
#   on a different filesystem than the target venv.
ENV UV_PYTHON_DOWNLOADS=0 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Install dependencies first, using only the lockfile + project metadata
# (bind-mounted, not copied, so this RUN layer is cached by Docker as long
# as pyproject.toml/uv.lock are unchanged — independent of app code edits).
#
# --no-install-project: install only the third-party dependencies declared
# in [project.dependencies], not the bakeroute-api project itself. The app
# is run directly from source via uvicorn below, so no package build/install
# step for the project is needed. This also means the `dev` optional
# dependency group (pytest, ruff, ...) is never installed, since it is
# never requested via --extra dev.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project

# Copy application source. Anything matched by .dockerignore (tests/,
# __pycache__/, .env*, etc.) is excluded from the build context entirely,
# so it never reaches this or the runtime stage.
COPY . /app

# -----------------------------------------------------------------------------
# Runtime stage
#
# Minimal slim image containing only the resolved venv + app source, run as
# a non-root user.
# -----------------------------------------------------------------------------
FROM python:3.12-slim

# Non-root user for the runtime process (security best practice).
RUN groupadd --system --gid 1000 app \
    && useradd --system --uid 1000 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app

EXPOSE 8000

# python:3.12-slim ships without curl/wget, so the health check uses the
# stdlib (urllib) instead of pulling in an extra apt package.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"]

# No --reload here: that is dev-only (see docs/execution-guide.md section 4).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
