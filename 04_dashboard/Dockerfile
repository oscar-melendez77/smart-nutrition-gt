# ---------------------------------------------------------------------------
# Dockerfile for the DASHBOARD (Cloud Run service "smart-nutrition-dashboard").
# Separate from the pipeline's Dockerfile in the project folder: this one only
# has Streamlit + the dashboard, so it's small and starts fast.
# Deploy from THIS folder:  gcloud run deploy smart-nutrition-dashboard --source . ...
# ---------------------------------------------------------------------------
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

# Cloud Run tells the app which port to use in $PORT (8080)
CMD streamlit run app.py \
    --server.port=${PORT:-8080} \
    --server.address=0.0.0.0 \
    --server.headless=true \
    --browser.gatherUsageStats=false
