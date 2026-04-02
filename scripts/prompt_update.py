import psycopg2
import requests

api_url = ""

def get_token():
    url = f"{api_url}/oauth/token"
    payload = {
        "client_id": "",
        "client_secret": "",
        "grant_type": "client_credentials"
    }
    response = requests.post(url, json=payload)

    if response.status_code == 200:
        token = response.json().get("access_token")
        return token
    else:
        raise Exception(f"Failed to get token: {response.status_code}, {response.text}")


def fetch_users():
    try:
        conn = psycopg2.connect(
            host="localhost",
            port="5432",
            database="",
            user="postgres",
            password=""
        )

        cursor = conn.cursor()

        cursor.execute("SELECT id, email FROM \"user\";")

        rows = cursor.fetchall()

        cursor.close()
        conn.close()
        return rows

    except Exception as e:
        print("Error:", e)


def fetch_user_data(email, token):
    url = f"{api_url}/api/external/v1/employees/{email}"
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(url, headers=headers)

    if response.status_code == 200:
        return response.json()
    else:
        print("error", response.text)
        return None


def update_user_settings(user_id, user_prompt):
    try:
        conn = psycopg2.connect(
            host="localhost",
            port="5432",
            database="",
            user="postgres",
            password=""
        )
        cursor = conn.cursor()

        query = """
        UPDATE "user"
        SET settings =(
            CASE
                WHEN settings = 'null' THEN '{}'::jsonb        
                ELSE settings::jsonb
            END
            || jsonb_build_object(
                'ui',
                CASE
                    WHEN jsonb_typeof(
                             CASE WHEN settings = 'null' THEN '{}'::jsonb ELSE settings::jsonb END -> 'ui'
                         ) = 'object'
                        THEN (CASE WHEN settings = 'null' THEN '{}'::jsonb ELSE settings::jsonb END -> 'ui')
                             || '{"system":"prompt"}'::jsonb
                    ELSE '{"system":"prompt"}'::jsonb
                END
            )
        )::text
        WHERE id = %s;
        """.replace("prompt", user_prompt)

        cursor.execute(query, (user_id,))
        conn.commit()

        print(f"✅ Updated settings for user_id: {user_id}")

        cursor.close()
        conn.close()

    except Exception as e:
        print(f"❌ Error updating settings for {user_id}: {e}")


if __name__ == "__main__":
    try:
        token = get_token()

        users = fetch_users()
        for user_id, email in users:
            print(f"\n🔹 Fetching data for ID: {user_id}, Email: {email}")
            user_data = fetch_user_data(email, token)
            if user_data is not None:
                print(user_data)
                user_name = user_data['data']['name']
                function_name = user_data['data']['sub_function_name']
                business_title = user_data['data']['business_title']
                company_name = user_data['data']['company_name']
                location = user_data['data']['location']
                user_prompt = f"""You are Project AI, a helpful assistant. Use the user’s persona info only when the query is relevant. Persona: {user_name}, {function_name}, {company_name}."""
                print(user_prompt)
                update_user_settings(user_id, user_prompt)

    except Exception as e:
        print("❌ Error:", e)

