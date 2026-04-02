from google.cloud import bigquery
from google.oauth2 import service_account
from google.auth.exceptions import DefaultCredentialsError, GoogleAuthError
import os
from pathlib import Path
from settings import GOOGLE_APPLICATION_CREDENTIALS

# # Set the path to your service account key
# SERVICE_ACCOUNT_PATH = Path(__file__).resolve().parent / "mcp-server" / "js-project-dslabs.json"
# os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(SERVICE_ACCOUNT_PATH)
#
# # The stored procedure call
CALL_QUERY = """
CALL `prism-prod-334613.prd.sp_project_get_viewership_genre`(
  'Hindi GEC', 2025, 32, '15-50 ABC', 'HSM', ['FTA'], ['SD']
);
"""

def test_stored_proc_call():
    # from pathlib import Path
    # current_dir = Path(__file__).resolve().parent
    # SERVICE_ACCOUNT_PATH = current_dir / "js-project-dslabs.json"
    # print(SERVICE_ACCOUNT_PATH)
    # print("Exists:", SERVICE_ACCOUNT_PATH.exists())

    try:
        credentials = service_account.Credentials.from_service_account_file(GOOGLE_APPLICATION_CREDENTIALS)
        bq_client = bigquery.Client(credentials=credentials, project="prism-prod-334613")
        # job = client.query(CALL_QUERY)
        # result = job.result()  # Waits for job to finish
        result = list(bq_client.query(CALL_QUERY).result())
        print(result[0])

        print("✅ Stored procedure executed successfully.")
        for row in result:
            print(dict(row))
        row = result[0]

    except DefaultCredentialsError:
        print("❌ Failed to load credentials from GOOGLE_APPLICATION_CREDENTIALS.")
    except GoogleAuthError as e:
        print(f"❌ Auth error: {e}")
    except Exception as e:
        print(f"❌ Error executing stored procedure: {e}")

if __name__ == "__main__":
    test_stored_proc_call()
