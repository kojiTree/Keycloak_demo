import os
import time
from urllib.parse import urlencode
from uuid import uuid4

import requests
from authlib.integrations.flask_client import OAuth
from authlib.jose import jwt, JoseError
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

ISSUER = f"{KEYCLOAK_BASE_URL}/realms/{KEYCLOAK_REALM}"
SERVER_METADATA_URL = f"{ISSUER}/.well-known/openid-configuration"

oauth = OAuth(app)
oauth.register(
    name="keycloak",
    client_id=KEYCLOAK_CLIENT_ID,
    client_secret=KEYCLOAK_CLIENT_SECRET,
    server_metadata_url=SERVER_METADATA_URL,
    client_kwargs={"scope": "openid profile email"},
)

# トークンはサーバー側メモリに保持（デモ用途）
token_store: dict[str, dict] = {}

# JWKSを雑にキャッシュ（デモなので簡易）
_jwks_cache = {"ts": 0, "jwks": None}
JWKS_TTL_SEC = 300  # 5分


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


def fetch_jwks():
    now = int(time.time())
    if _jwks_cache["jwks"] and now - _jwks_cache["ts"] < JWKS_TTL_SEC:
        return _jwks_cache["jwks"]

    metadata = oauth.keycloak.load_server_metadata()
    jwks_uri = metadata.get("jwks_uri")
    if not jwks_uri:
        raise RuntimeError("jwks_uri not found")

    r = requests.get(jwks_uri, timeout=5)
    r.raise_for_status()
    jwks = r.json()

    _jwks_cache["jwks"] = jwks
    _jwks_cache["ts"] = now
    return jwks


def verify_access_token(access_token: str) -> dict:
    jwks = fetch_jwks()

    claims_options = {
        "iss": {"essential": True, "value": ISSUER},
        "exp": {"essential": True},
    }

    claims = jwt.decode(access_token, jwks, claims_options=claims_options)
    claims.validate()
    c = dict(claims)

    # aud は "account" なので固定比較しない。
    # 代わりに azp (authorized party) を見る
    if c.get("azp") != KEYCLOAK_CLIENT_ID:
        raise PermissionError(f"azp mismatch: {c.get('azp')}")

    return c


@app.route("/")
def index():
    user_claims = session.get("user_claims")
    roles = session.get("roles", [])
    if not user_claims:
        return render_template_string(
            """
            <h1>Keycloak + Flask OIDC デモ</h1>
            <p>ログインして検証済みクレームとロールを確認できます。</p>
            <a href="{{ url_for('login') }}">Keycloakでログイン</a>
            """,
        )

    return render_template_string(
        """
        <h1>ログイン中</h1>
        <p><a href="{{ url_for('protected') }}">/protected へ</a> | <a href="{{ url_for('logout') }}">ログアウト</a></p>

        <h2>Verified Claims (from access_token)</h2>
        <ul>
          <li>sub: {{ user_claims.get("sub") }}</li>
          <li>preferred_username: {{ user_claims.get("preferred_username") }}</li>
          <li>email: {{ user_claims.get("email") or "なし" }}</li>
        </ul>

        <h2>付与ロール</h2>
        {% if roles %}
          <ul>{% for r in roles %}<li>{{ r }}</li>{% endfor %}</ul>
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
    # ここでは「保存だけ」。中身を信じるのは /protected で検証してから
    store_token(token)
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
    token = get_token()
    if not token or "access_token" not in token:
        return redirect(url_for("login"))

    try:
        claims = verify_access_token(token["access_token"])
        print("aud=", claims.get("aud"), "azp=", claims.get("azp"))
    except PermissionError:
        clear_token()
        session.clear()
        return redirect(url_for("login"))

    return render_template_string(
        "<h1>Protected</h1><pre>{{ c|tojson(indent=2) }}</pre>",
        c=claims,
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
