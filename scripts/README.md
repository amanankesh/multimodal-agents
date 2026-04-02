# `scripts/`

Small **ad-hoc Python utilities** for database/API maintenance. They are **not** imported by `gemini_router/`, `mcp-server/`, or other services. Expect **placeholders** for hosts, passwords, and OAuth client settings—fill in for your environment or refactor to environment variables.

---

## Directory layout

```
scripts/
├── prompt_update.py                  # OAuth token + Postgres users + prompt-related updates
├── chat_background_image_update.py   # Postgres query on `user` table; chat background image logic
└── README.md                         # This file
```

---

## What each file does

| File | Role |
|------|------|
| `prompt_update.py` | Connects to an OAuth token URL (`api_url` + `/oauth/token`) with client credentials, then uses **psycopg2** to talk to a **Postgres** database (`localhost` in the stub). Contains functions such as `get_token`, `fetch_users`, and logic to update prompts or related records—**review and set `api_url`, client id/secret, and DB credentials** before use. |
| `chat_background_image_update.py` | Opens a Postgres connection, runs `SELECT id, email FROM "user"`, and includes follow-on logic for updating chat background images (paths/URLs depend on how you complete the script). **Set host, database, user, password** before running. |

---

## Run

Use a virtualenv with `psycopg2` / `requests` as required:

```bash
cd scripts
python -m venv .venv && source .venv/bin/activate
pip install psycopg2-binary requests  # add any imports your edited script needs
python prompt_update.py
# or
python chat_background_image_update.py
```

Do **not** commit production credentials; prefer env vars or a secrets manager.
