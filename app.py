import os
from urllib.parse import urlencode
from uuid import uuid4

from authlib.integrations.flask_client import OAuth
from dotenv import load_dotenv
from flask import Flask, redirect, render_template_string, session, url_for

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-me")

KEYCLOAK_BASE_URL = os.getenv("KEYCLOAK_BASE_URL", "http://localhost:8080")
KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "demo")
KEYCLOAK_CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "flask-app")
KEYCLOAK_CLIENT_SECRET = os.getenv("KEYCLOAK_CLIENT_SECRET", "changeme")
OIDC_REDIRECT_URI = os.getenv("OIDC_REDIRECT_URI", "http://localhost:5000/callback")
OIDC_LOGOUT_REDIRECT = os.getenv("OIDC_LOGOUT_REDIRECT", "http://localhost:5000/")

SERVER_METADATA_URL = (
    f"{KEYCLOAK_BASE_URL}/realms/{KEYCLOAK_REALM}/.well-known/openid-configuration"
)

oauth = OAuth(app)
oauth.register(
    name="keycloak",
    client_id=KEYCLOAK_CLIENT_ID,
    client_secret=KEYCLOAK_CLIENT_SECRET,
    server_metadata_url=SERVER_METADATA_URL,
    client_kwargs={"scope": "openid profile email"},
)

# トークンはサーバー側メモリに保持し、クッキーには保存しない
token_store: dict[str, dict] = {}


def get_token():
    key = session.get("token_store_key")
    if not key:
        return None
    return token_store.get(key)


def store_token(token: dict):
    token_key = session.get("token_store_key") or uuid4().hex
    token_store[token_key] = token
    session["token_store_key"] = token_key


def clear_token():
    key = session.pop("token_store_key", None)
    if key:
        token_store.pop(key, None)


def extract_roles(claims: dict) -> list[str]:
    realm_roles = claims.get("realm_access", {}).get("roles", []) or []
    resource_roles = (
        claims.get("resource_access", {})
        .get(KEYCLOAK_CLIENT_ID, {})
        .get("roles", [])
        or []
    )
    return sorted(set(realm_roles + resource_roles))


@app.route("/")
def index():
    user_claims = session.get("user_claims")
    roles = session.get("roles", [])
    if not user_claims:
        return render_template_string(
            """
            <h1>Keycloak + Flask OIDC デモ</h1>
            <p>ログインして ID Token のクレームとロールを確認できます。</p>
            <a href="{{ url_for('login') }}">Keycloakでログイン</a>
            """,
        )

    return render_template_string(
        """
        <h1>ログイン中</h1>
        <p><a href="{{ url_for('protected') }}">/protected へ</a> | <a href="{{ url_for('logout') }}">ログアウト</a></p>
        <h2>ID Token Claims</h2>
        <ul>
          <li>sub: {{ user_claims.get("sub") }}</li>
          <li>preferred_username: {{ user_claims.get("preferred_username") }}</li>
          <li>email: {{ user_claims.get("email") or "なし" }}</li>
        </ul>
        <h2>付与ロール</h2>
        {% if roles %}
          <ul>
          {% for r in roles %}
            <li>{{ r }}</li>
          {% endfor %}
          </ul>
        {% else %}
          <p>ロールなし</p>
        {% endif %}
        """,
        user_claims=user_claims,
        roles=roles,
    )


@app.route("/login")
def login():
    return oauth.keycloak.authorize_redirect(redirect_uri=OIDC_REDIRECT_URI)


@app.route("/callback")
def callback():
    token = oauth.keycloak.authorize_access_token()

    # OIDCのクレームは userinfo を優先（無ければ id_token をデコード）
    user_claims = token.get("userinfo")
    if not user_claims:
        # id_token を検証なしで中身だけ見たい場合（デモ用途）
        # ※本番は検証必須
        from authlib.jose import jwt
        user_claims = jwt.decode(token["id_token"], key=None, claims_options={"iss": {"essential": False}})

    store_token(token)
    session["user_claims"] = dict(user_claims)
    session["roles"] = extract_roles(session["user_claims"])
    return redirect(url_for("protected"))


@app.route("/logout")
def logout():
    token = get_token()
    clear_token()
    session.clear()

    metadata = oauth.keycloak.load_server_metadata()
    logout_endpoint = metadata.get("end_session_endpoint")
    if logout_endpoint:
        params = {
            "client_id": KEYCLOAK_CLIENT_ID,
            "post_logout_redirect_uri": OIDC_LOGOUT_REDIRECT,
        }
        if token and token.get("id_token"):
            params["id_token_hint"] = token["id_token"]
        return redirect(f"{logout_endpoint}?{urlencode(params)}")
    return redirect(url_for("index"))


@app.route("/protected")
def protected():
    user_claims = session.get("user_claims")
    if not user_claims:
        return redirect(url_for("login"))

    return render_template_string(
        """
        <h1>Protected</h1>
        <p>このページはログイン必須です。</p>
        <pre>{{ user_claims | tojson(indent=2) }}</pre>
        <p><a href="{{ url_for('index') }}">トップへ戻る</a></p>
        """,
        user_claims=user_claims,
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
