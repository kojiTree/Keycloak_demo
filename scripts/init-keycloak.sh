#!/usr/bin/env bash
set -euo pipefail

COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"
KEYCLOAK_CONTAINER="${KEYCLOAK_CONTAINER:-keycloak}"
BASE_URL="${KEYCLOAK_BASE_URL:-http://localhost:8080}"
ADMIN_USER="${KEYCLOAK_ADMIN:-admin}"
ADMIN_PASSWORD="${KEYCLOAK_ADMIN_PASSWORD:-admin}"

REALM="demo"
CLIENT_ID="flask-app"
USER_NAME="demo"
USER_PASSWORD="demo"
ROLE_NAME="demo-user"

kc() {
  ${COMPOSE_CMD} exec -T "${KEYCLOAK_CONTAINER}" /opt/keycloak/bin/kcadm.sh "$@"
}

wait_for_keycloak() {
  echo "Keycloak の起動を待機中 (${BASE_URL}) ..."
  until curl -fsS "${BASE_URL}/realms/master" >/dev/null 2>&1; do
    sleep 2
  done
  echo "Keycloak 応答 OK"
}

ensure_realm() {
  if ! kc get "realms/${REALM}" >/dev/null 2>&1; then
    echo "Realm ${REALM} を作成します"
    kc create realms -s realm="${REALM}" -s enabled=true >/dev/null
  else
    echo "Realm ${REALM} は既に存在します"
  fi
}

ensure_role() {
  if ! kc get "roles/${ROLE_NAME}" -r "${REALM}" >/dev/null 2>&1; then
    echo "Realm role ${ROLE_NAME} を作成します"
    kc create roles -r "${REALM}" -s name="${ROLE_NAME}" -s 'description=Demo realm role' >/dev/null
  else
    echo "Realm role ${ROLE_NAME} は既に存在します"
  fi
}

ensure_client() {
  local client_uuid
  client_uuid=$(
    kc get clients -r "${REALM}" -q clientId="${CLIENT_ID}" \
      | grep -oP '"id"\s*:\s*"\K[^"]+' | head -n1 || true
  )

  if [[ -z "${client_uuid}" ]]; then
    echo "Client ${CLIENT_ID} を作成します"
    kc create clients -r "${REALM}" \
      -s clientId="${CLIENT_ID}" \
      -s enabled=true \
      -s protocol=openid-connect \
      -s publicClient=false \
      -s standardFlowEnabled=true \
      -s directAccessGrantsEnabled=false \
      -s serviceAccountsEnabled=false \
      -s redirectUris='["http://localhost:5000/callback"]' \
      -s webOrigins='["http://localhost:5000"]' \
      -s 'attributes."post.logout.redirect.uris"="http://localhost:5000/*"' \
      >/dev/null

    client_uuid=$(
      kc get clients -r "${REALM}" -q clientId="${CLIENT_ID}" \
        | grep -oP '"id"\s*:\s*"\K[^"]+' | head -n1 || true
    )
  else
    echo "Client ${CLIENT_ID} は既に存在します"
  fi

  if [[ -z "${client_uuid}" ]]; then
    echo "Client ID の取得に失敗しました" >&2
    exit 1
  fi

  echo "${client_uuid}"
}

ensure_user() {
  local user_id
  user_id=$(
    kc get users -r "${REALM}" -q username="${USER_NAME}" \
      | grep -oP '"id"\s*:\s*"\K[^"]+' | head -n1 || true
  )
  if [[ -z "${user_id}" ]]; then
    echo "ユーザー ${USER_NAME} を作成します"
    kc create users -r "${REALM}" -s username="${USER_NAME}" -s enabled=true >/dev/null
    user_id=$(
      kc get users -r "${REALM}" -q username="${USER_NAME}" \
        | grep -oP '"id"\s*:\s*"\K[^"]+' | head -n1 || true
    )
  else
    echo "ユーザー ${USER_NAME} は既に存在します"
  fi

  if [[ -z "${user_id}" ]]; then
    echo "ユーザー ID の取得に失敗しました" >&2
    exit 1
  fi

  echo "ユーザー ${USER_NAME} のパスワードを設定します"
  kc set-password -r "${REALM}" --userid "${user_id}" --new-password "${USER_PASSWORD}" --temporary=false >/dev/null

  echo "ユーザー ${USER_NAME} にロール ${ROLE_NAME} を付与します"
  kc add-roles -r "${REALM}" --uusername "${USER_NAME}" --rolename "${ROLE_NAME}" >/dev/null 2>&1 || true
}

main() {
  wait_for_keycloak
  kc config credentials --server "${BASE_URL}" --realm master --user "${ADMIN_USER}" --password "${ADMIN_PASSWORD}" >/dev/null

  ensure_realm
  ensure_role
  client_uuid="$(ensure_client)"
  ensure_user

  cat <<EOF
---
✅ Keycloak 初期化（secret取得以外）完了

Realm       : ${REALM}
Client      : ${CLIENT_ID}
Client UUID : ${client_uuid}
User        : ${USER_NAME} / ${USER_PASSWORD}
Role        : ${ROLE_NAME}

次の手順:
1) Keycloak Admin UI で client secret を取得して .env に貼る
   - http://localhost:8080 へ admin/admin でログイン
   - Realm を demo に切替
   - Clients -> ${CLIENT_ID} -> Credentials -> Client secret をコピー
   - .env の KEYCLOAK_CLIENT_SECRET=... に貼り付け

EOF
}

main "$@"
