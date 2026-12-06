# cloud (the daily run in Google Cloud)

The pipeline runs by itself every day in Google Cloud, even with your PC off:

```
Cloud Scheduler (00:00 Guatemala) --starts--> Cloud Run job "smart-nutrition-daily"
                                                 |
                                                 v
                                   container built from ../Dockerfile
                                   python cloud/run_pipeline.py
                                     1. download state/last_seen.json from the bucket
                                     2. dagster job execute (same definitions.py as on your PC):
                                        check -> extract -> GCS -> BigQuery -> dbt -> save state
                                     3. exit 0 (OK) or 1 (failed)
```

- **Cloud Run job**: runs a container until it finishes, then stops. You pay only for the minutes it runs (a few cents a month, from your credits).
- **Cloud Scheduler**: Google's cron. It starts the job at midnight.
- **Secret Manager**: keeps the USDA key. The job gets it as the `USDA_API_KEY` environment variable.
- **No key file in the cloud**: the job runs *as* the service account `smart-nutrition-pipeline`, so it logs in by itself. `DBT_BQ_METHOD=oauth` (set in the Dockerfile) tells dbt to do the same.
- The container is thrown away after each run. Everything that matters lives in the bucket (raw files, `state/last_seen.json`) and in BigQuery.

The Dagster schedule on your PC is now **off** by default, so the work doesn't run twice. `start_dagster.bat` still works for running things by hand.

## Deploying (one time)
Run these in PowerShell from the project folder.

```powershell
$PROJECT = "smart-nutrition-jm01"
$REGION = "us-central1"
$SA = "smart-nutrition-pipeline@$PROJECT.iam.gserviceaccount.com"
$PROJECT_NUMBER = gcloud projects describe $PROJECT --format="value(projectNumber)"

# 1. Turn on the services
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com cloudscheduler.googleapis.com secretmanager.googleapis.com

# 2. Let Cloud Build (it builds the container) do its work
gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com" --role="roles/run.builder" --condition=None

# 3. Put the USDA key in Secret Manager and let the robot read it
$USDA = ((Get-Content .env | Select-String '^USDA_API_KEY=').ToString().Split('=', 2)[1]).Trim()
[IO.File]::WriteAllText("$env:TEMP\usda.txt", $USDA)
gcloud secrets create usda-api-key --data-file="$env:TEMP\usda.txt"
Remove-Item "$env:TEMP\usda.txt"
gcloud secrets add-iam-policy-binding usda-api-key --member="serviceAccount:$SA" --role="roles/secretmanager.secretAccessor"

# 4. Build the container and create the job
gcloud run jobs deploy smart-nutrition-daily --source . --region $REGION --service-account $SA `
  --set-env-vars "GCP_PROJECT_ID=$PROJECT,GCS_BUCKET=$PROJECT-lake,GCP_LOCATION=us-central1" `
  --set-secrets "USDA_API_KEY=usda-api-key:latest" `
  --memory 4Gi --cpu 2 --task-timeout 2h --max-retries 0

# 5. Run it once now (the first run downloads everything, 10-20 minutes)
gcloud run jobs execute smart-nutrition-daily --region $REGION --wait

# 6. Schedule it every day at midnight, Guatemala time
gcloud run jobs add-iam-policy-binding smart-nutrition-daily --region $REGION --member="serviceAccount:$SA" --role="roles/run.invoker"
gcloud scheduler jobs create http smart-nutrition-daily-trigger --location $REGION `
  --schedule="0 0 * * *" --time-zone="America/Guatemala" `
  --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/smart-nutrition-daily:run" `
  --http-method=POST --oauth-service-account-email=$SA
```

## After you change the code
Run step 4 again. It rebuilds the container with your new code.

## Watching it
- Runs and logs: https://console.cloud.google.com/run/jobs (click `smart-nutrition-daily`, then an execution, then **Logs**).
- Start a run by hand: `gcloud run jobs execute smart-nutrition-daily --region us-central1`
- Start the scheduled trigger now: `gcloud scheduler jobs run smart-nutrition-daily-trigger --location us-central1`
