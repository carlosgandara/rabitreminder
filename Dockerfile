FROM node:24-bookworm-slim AS browser
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY frontend ./frontend
RUN npm run build:neon-auth

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 REQUIRE_EXISTING_DATABASE=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-postgres.txt
COPY *.py ./
COPY templates templates
COPY static static
COPY frontend frontend
COPY --from=browser /build/static/js/neon-signup.bundle.js ./static/js/
USER 10001
CMD ["sh","-c","exec gunicorn --preload --bind 0.0.0.0:${PORT:-8000} --workers 1 wsgi:app"]
