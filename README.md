# Keycloak + Flask OIDC デモ

Keycloak が **認証（ログイン）** を担当し、Flask が **Keycloak の発行するトークン／ユーザー情報を使ってログイン状態を管理**する最小構成のデモです。
すべてローカル（Docker + Python）で完結し、**Keycloakの基本概念とOIDCの流れを理解する**ことを目的としています。

---

## ファイル構成

```
.
├── .env.example
├── app.py                  # Flask アプリ本体 (authlib で OIDC クライアント)
├── docker-compose.yml      # Keycloak(Quarkus) + Postgres
├── requirements.txt
└── scripts
    └── init-keycloak.sh    # Keycloak 初期設定（client secret 取得は行わない）
```

---

## 前提

* Ubuntu 22.04（動作確認想定）
* Docker / docker compose
* Python 3.10 以上（venv が使えること）

---

## 起動手順（**この順番が正解**）

### 1. リポジトリへ移動

```bash
cd ~/Keycloak_demo
```

---

### 2. Keycloak + Postgres を起動

```bash
docker compose up -d
```

* Keycloak 管理画面: [http://localhost:8080](http://localhost:8080)
* 管理者ログイン: `admin / admin`

---

### 3. Keycloak 初期設定

```bash
./scripts/init-keycloak.sh
```

このスクリプトが行うこと：

* Realm `demo` の作成
* Client `flask-app` の作成（Confidential / Authorization Code）
* Realm Role `demo-user` の作成
* User `demo / demo` の作成
* `demo-user` ロールを `demo` ユーザーに付与

> ⚠️ **client secret の取得はこのスクリプトでは行いません**
> （Keycloak / kcadm の仕様差異やJSON出力不安定性を避けるため）

---

### 4. client secret を手動で取得（重要）

1. ブラウザで [http://localhost:8080](http://localhost:8080) にアクセス
2. `admin / admin` でログイン
3. 左上の Realm を **`demo`** に切り替え
4. **Clients → flask-app → Credentials**
5. **Client secret** をコピー

`.env.example` を `.env` にコピーし、以下を設定します：

```bash
cp .env.example .env
```

```env
KEYCLOAK_CLIENT_SECRET=<ここにコピーした値>
```

---

### 5. Python 仮想環境と依存関係のセットアップ

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

### 6. Flask アプリの起動

```bash
python app.py
```

---

### 7. 動作確認

1. ブラウザで [http://localhost:5000](http://localhost:5000) にアクセス
2. 未ログイン状態 → Keycloak のログイン画面へリダイレクト
3. `demo / demo` でログイン
4. Flask 側でユーザー情報・ロールが表示されれば成功

---

## Flask アプリについて

* ポート: `5000`

* ルート:

  * `/` : 未ログインならログイン誘導、ログイン済みならユーザー情報表示
  * `/login` : Keycloak へリダイレクト
  * `/callback` : 認可コードを受け取りトークン交換
  * `/protected` : ログイン必須ページ
  * `/logout` : Flask セッション破棄 + Keycloak logout

* トークンは **サーバー側セッションのみで管理**

* クッキーに JWT を直接保存しない

---

## OIDC の流れ（簡易）

```
ブラウザ -> Flask (/login)
        <- 302: Keycloak の認証画面へ
ブラウザ -> Keycloak で認証 (demo/demo)
        <- 302: /callback?code=... に認可コード
Flask    -> token endpoint でコード交換
Flask    -> ID Token 検証・セッション保存
ブラウザ <- ログイン後ページ表示
```

---


## 後片付け

```bash
docker compose down
```

データも含めて削除する場合：

```bash
docker compose down -v
```


## DB確認
```sh
docker compose exec postgres psql -U keycloak keycloak
```
※ keycloakは`realm.id`によって「国」が違う。`master`は特別なrealm。
 ユーザーを団体で分ける場合は、どっちか
 - realmで分ける＝厳密
 - groupで分ける＝ミスらなければ問題なし


# client デモ

## Clientsから追加：

1) General settings（Step 1）
- Client type: OpenID Connect
- Client ID: robot-001（例）
- Name: 任意
→ Next

2) Capability config（Step 2)

✅ まず最重要：Client authentication を ON
これを ON にしないと client_secret が発行されず、client_credentials が成立しません。

> ✅ Client authentication：ON（画像だと Off になってるやつ）  
> ✅ Authentication flow はこうする（Robot用）  
> ❌ Standard flow（UIログイン用） → OFF  
> ❌ Implicit flow → OFF  
> ❌ Direct access grants（ユーザーパスワードログイン用） → OFF  
> ✅ Service accounts roles → ON  
> ❌ OAuth 2.0 Device Authorization Grant → OFF（必要なら後で）  
> ❌ OIDC CIBA Grant → OFF  

→ Next

3) Login settings（Step 3）

Robotにはログイン画面がないので、ここは基本いらないです。
空でOK→ Save

## 実行
Clients → robot-001 → Credentials
Client secret をコピー
```sh
REALM=demo
CLIENT_ID=robot-001
CLIENT_SECRET=<client_secret>

curl -s \
  -d "grant_type=client_credentials" \
  -d "client_id=${CLIENT_ID}" \
  -d "client_secret=${CLIENT_SECRET}" \
  "http://localhost:8080/realms/${REALM}/protocol/openid-connect/token" | jq
```
