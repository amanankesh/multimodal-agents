# mcp_server/settings.py

from pathlib import Path
import os

BQ_PROJECT="prism-prod-334613"

BASE_DIR = Path(__file__).resolve().parent
GOOGLE_APPLICATION_CREDENTIALS = BASE_DIR / "js-project-dslabs.json"

# Export it as env var so GCP libraries pick it up automatically
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(GOOGLE_APPLICATION_CREDENTIALS)
