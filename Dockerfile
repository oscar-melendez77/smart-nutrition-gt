# ---------------------------------------------------------------------------
# Dockerfile: the recipe for the container that runs the pipeline in Cloud Run.
# A container is a small Linux computer with Python, our packages and our
# code inside. Google builds it from this file (gcloud run jobs deploy --source).
# ---------------------------------------------------------------------------

# 1) Start from an official image that already has Python
FROM python:3.13-slim

# 2) Settings: print logs right away, and where Dagster keeps its temporary files
ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    DAGSTER_HOME=/tmp/dagster_home \
    DBT_BQ_METHOD=oauth

# 3) Install the Python packages first (this layer is cached between builds
#    as long as requirements.txt doesn't change, so builds are faster)
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4) Copy our code (.gcloudignore keeps out secrets, data and the .venv)
COPY . .
RUN mkdir -p /tmp/dagster_home data/raw data/state

# 5) What runs when the job starts
CMD ["python", "cloud/run_pipeline.py"]
