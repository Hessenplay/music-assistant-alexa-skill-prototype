#!/usr/bin/env bash
# Synthetic data only. No account login, external site access or production services.
set -euo pipefail
image=ytmusic-auth-pilot:ci
network=ytmusic-pilot-ci
app=ytmusic-pilot
data=$(mktemp -d)
# Synthetic Supervisor mount: allow traversal by container UID without granting listing or write access.
chmod 0711 "$data"
cleanup() {
  local status=$?
  if [ "$status" != 0 ]; then docker logs "$app" 2>&1 || true; fi
  docker rm -f "$app" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  sudo rm -rf "$data"
}
trap cleanup EXIT
printf '%s\n' '{"WEB_AUTHENTICATION_PASSWORD":"synthetic-pilot-test-only"}' > "$data/options.json"
chmod 600 "$data/options.json"
docker pull curlimages/curl:8.12.1
docker network create --internal --subnet 172.30.32.0/24 "$network"
start() {
  docker run -d --name "$app" --network "$network" --ip 172.30.32.4 \
    -e FF_OPEN_URL=about:blank -v "$data:/data" "$image"
}
request() {
  local source="$1" port="$2"
  docker run --rm --network "$network" --ip "$source" curlimages/curl:8.12.1 \
    --connect-timeout 2 --max-time 5 -s -o /dev/null -w '%{http_code}' \
    "http://172.30.32.4:$port/"
}
start
ready=0
for i in $(seq 1 30); do
  code=$(request 172.30.32.2 5800 || true)
  case "$code" in 200|302|303|401) ready=1; break;; esac
  sleep 2
done
if [ "$ready" != 1 ]; then
  docker logs "$app"
  exit 1
fi
# Exercise the exact HA subpath redirect rather than accepting arbitrary 302s.
prefix=/api/hassio_ingress/synthetic_ci_prefix
headers=$(docker run --rm --network "$network" --ip 172.30.32.2 curlimages/curl:8.12.1 \
  --connect-timeout 2 --max-time 5 -s -D - -o /dev/null \
  -H "X-Forwarded-Prefix: $prefix" -H "X-Ingress-Path: $prefix" \
  http://172.30.32.4:5800/ | tr -d '\r')
printf '%s\n' "$headers" | grep -qiE "^Location: ${prefix}/login/$" || { echo "Unexpected synthetic redirect response:"; printf '%s\n' "$headers"; exit 1; }
printf '%s\n' "$headers" | grep -qiE "^Set-Cookie: login_success_url=.*;[[:space:]]*Path=${prefix}/" || { echo "Unexpected synthetic cookie scope:"; printf '%s\n' "$headers"; exit 1; }
# Legacy header still supported, without any real session or secret.
legacy=$(docker run --rm --network "$network" --ip 172.30.32.2 curlimages/curl:8.12.1 \
  --connect-timeout 2 --max-time 5 -s -D - -o /dev/null \
  -H "X-Ingress-Path: $prefix" http://172.30.32.4:5800/ | tr -d '\r')
printf '%s\n' "$legacy" | grep -qiE "^Location: ${prefix}/login/$" || { echo "Unexpected legacy redirect:"; printf '%s\n' "$legacy"; exit 1; }
test "$(request 172.30.32.3 5800)" = 403
for port in 5801 5802 5900; do
  code=$(request 172.30.32.3 "$port" || true)
  test "$code" = 000
done
# Wait for the virtual audio sink. No physical host audio or microphone access.
audio_ready=0
for i in $(seq 1 30); do
  if docker logs "$app" 2>&1 | grep -F 'PulseAudio server connection established' >/dev/null; then
    audio_ready=1; break
  fi
  sleep 1
done
test "$audio_ready" = 1
docker exec "$app" sh -ec 'test "$WEB_AUDIO" = 1; test "$WEB_MICROPHONE" = 0'
echo "Audio recorder connected to PulseAudio; microphone disabled."
# The ingress and loopback setup services start independently.
setup_ready=0
for i in $(seq 1 30); do
  if docker exec "$app" python3 -c 'import urllib.request; r=urllib.request.urlopen("http://127.0.0.1:5802/", timeout=2); assert r.status==200 and b"YouTube Music Auth Manager" in r.read()' 2>/dev/null; then
    setup_ready=1; break
  fi
  sleep 1
done
test "$setup_ready" = 1
docker exec "$app" sh -ec 'test "$(stat -c %a /data/managed_pairing)" = 700; test "$(stat -c %u:%g /data/managed_pairing)" = "${USER_ID:-1000}:${GROUP_ID:-1000}"'
docker exec "$app" python3 -c 'import json,urllib.request; s=json.load(urllib.request.urlopen("http://127.0.0.1:5802/status",timeout=5)); assert s["pairing"]=={"state":"not_connected"}'
docker exec "$app" python3 -c 'import urllib.request,urllib.error; req=urllib.request.Request("http://127.0.0.1:5802/pairing/start",data=b"{}",headers={"Origin":"http://evil.example","X-Managed-UI":"1","Content-Type":"application/json"}); exec("try:\n urllib.request.urlopen(req,timeout=5)\nexcept urllib.error.HTTPError as e:\n assert e.code==403\nelse:\n raise AssertionError(\"Cross-origin pairing accepted\")")'
docker exec "$app" python3 -c 'import urllib.request, urllib.error; req=urllib.request.Request("http://127.0.0.1:5802/", headers={"Host":"unexpected.invalid"}); exec("try:\n urllib.request.urlopen(req, timeout=5)\nexcept urllib.error.HTTPError as e:\n assert e.code == 403\nelse:\n raise AssertionError(\"Unexpected Host accepted\")")'
docker exec "$app" python3 -c 'import json, time, urllib.request; exec("for _ in range(25):\n s=json.load(urllib.request.urlopen(\"http://127.0.0.1:5802/status\",timeout=5))\n if s[\"checked_at\"]: break\n time.sleep(1)\nelse: raise AssertionError(\"No health snapshot\")"); assert s["playback_verified"] is False; assert s["provider"]["state"] == "not_configured"; assert s["state"] == "ma_unreachable"; assert s["stale"] is False; assert s["events"]; assert "synthetic-pilot-test-only" not in json.dumps(s)'
docker exec "$app" sh -ec 'test "$(readlink /config/profile)" = /data/profile; test "$(stat -c %a /data/profile)" = 700; touch /data/profile/ci-marker'
docker rm -f "$app"
start
ready=0
for i in $(seq 1 30); do
  code=$(request 172.30.32.2 5800 || true)
  case "$code" in 200|302|303|401) ready=1; break;; esac
  sleep 2
done
test "$ready" = 1
docker exec "$app" test -f /config/profile/ci-marker
echo "Ingress isolation, closed backend ports and synthetic profile persistence passed."
