FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# app/ plus config/ (um_checklist.json is required by the audit engine at
# runtime) and templates/ (docxtpl club templates, if present)
COPY app ./app
COPY config ./config
COPY templates* ./templates/

EXPOSE 8000
# --proxy-headers so Railway's proxy gives us the real client IP (hardening §5)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
