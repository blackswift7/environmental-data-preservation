FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore
WORKDIR /app
RUN useradd --uid 1000 --create-home app && install -d -o app -g app /data
COPY requirements/ requirements/
RUN pip install -r requirements/base.txt

# Development and tests: compose.yaml mounts the source tree over /app.
FROM base AS dev
# Tool caches stay out of the mounted source tree, which may belong to another user.
ENV RUFF_CACHE_DIR=/tmp/ruff PYTEST_ADDOPTS="-p no:cacheprovider"
RUN pip install -r requirements/dev.txt
COPY . .
USER app
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]

# Default target: no test tools, static files collected, gunicorn.
FROM base AS runtime
COPY . .
# collectstatic needs settings to load; these values are not kept in the image.
RUN DJANGO_SECRET_KEY=build POSTGRES_DB=build POSTGRES_USER=build POSTGRES_PASSWORD=build \
    python manage.py collectstatic --noinput
USER app
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120"]
