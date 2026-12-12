#!/usr/bin/env bash
# Real MA image + actual auth-manager image, no production account or HA mount.
set -euo pipefail
tmp=$(mktemp -d)
net=managed-pairing-e2e
ma=ma-pairing
client=manager-pairing
cleanup() {
  local rc=$?
  if [ "$rc" -ne 0 ]; then
    # Only ephemeral synthetic instance logs. Never print state databases or request bodies.
    docker logs --tail 100 "$ma" 2>&1 || true
    docker logs --tail 100 "$client" 2>&1 || true
  fi
  docker rm -f "$client" "$ma" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  sudo rm -rf "$tmp"
}
trap cleanup EXIT
mkdir "$tmp/ma" "$tmp/client" "$tmp/tls"
chmod 0711 "$tmp" "$tmp/client" "$tmp/tls"
# Trust a unique test-only CA, not an insecure TLS verification bypass.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=Managed-Pairing-CI-CA \
  -addext basicConstraints=critical,CA:TRUE \
  -addext keyUsage=critical,keyCertSign,cRLSign -addext subjectKeyIdentifier=hash -keyout "$tmp/ca.key" -out "$tmp/tls/ca.crt" 2>/dev/null
openssl req -new -newkey rsa:2048 -nodes -subj /CN=ma-pairing \
  -keyout "$tmp/ma/server.key" -out "$tmp/server.csr" 2>/dev/null
printf '%s\n' 'subjectAltName=DNS:ma-pairing' 'extendedKeyUsage=serverAuth' 'basicConstraints=critical,CA:FALSE' \
  'keyUsage=critical,digitalSignature,keyEncipherment' 'subjectKeyIdentifier=hash' 'authorityKeyIdentifier=keyid,issuer' > "$tmp/ext"
openssl x509 -req -in "$tmp/server.csr" -CA "$tmp/tls/ca.crt" -CAkey "$tmp/ca.key" \
  -CAcreateserial -days 1 -extfile "$tmp/ext" -out "$tmp/ma/server.crt" 2>/dev/null
openssl verify -x509_strict -purpose sslserver -verify_hostname ma-pairing -CAfile "$tmp/tls/ca.crt" "$tmp/ma/server.crt"
chmod 644 "$tmp/tls/ca.crt"
# Seed only a new temporary MA instance. The internal Docker network has no\n# default multicast route; native discovery all mode uses explicit interface IPs.
printf '%s\n' '{"core":{"discovery":{"domain":"discovery","values":{"zeroconf_interfaces":"all","upnp_network_scan":false}},"webserver":{"domain":"webserver","values":{"bind_ip":"0.0.0.0","bind_port":8095,"enable_ssl":true,"ssl_certificate":"/data/server.crt","ssl_private_key":"/data/server.key"}}}}' > "$tmp/ma/settings.json"
python3 - "$tmp/tls/ca.crt" "$tmp/client/options.json" <<'PY'
import json, sys
from pathlib import Path
Path(sys.argv[2]).write_text(json.dumps({
    "WEB_AUTHENTICATION_PASSWORD": "synthetic-browser-only-ci",
    "MA_PAIRING_ORIGIN": "https://ma-pairing:8449",
    "MA_PAIRING_CA": Path(sys.argv[1]).read_text(),
}))
PY
chmod 600 "$tmp/client/options.json"
docker network create --internal --subnet 172.30.32.0/24 "$net"
start_ma() {
  docker run -d --name "$ma" --network "$net" --ip 172.30.32.5 \
    -e MA_MANAGED_PAIRING_ENABLED=1 -e MA_MANAGED_DEVICE_ENABLED=1 \
    -e MA_MANAGED_DEVICE_BIND=172.30.32.5 -e MA_MANAGED_DEVICE_PORT=8449 \
    -e MA_MANAGED_DEVICE_CERT=/data/server.crt -e MA_MANAGED_DEVICE_KEY=/data/server.key \
    -v "$tmp/ma:/data" ma-pairing:ci --safe-mode
}
start_client() {
  docker run -d --name "$client" --network "$net" --ip 172.30.32.4 \
    -e FF_OPEN_URL=about:blank \
    -v "$tmp/tls:/test-ca:ro" -v "$tmp/client:/data" ytmusic-auth-pilot:ci
}
phase() {
  docker exec -i "$client" python3 - "$1" < integration/pairing_e2e.py
}
start_ma
start_client
echo "Waiting for native TLS and local client services (isolated network)."
phase connect
docker stop -t 25 "$client" "$ma" >/dev/null
docker rm "$client" "$ma" >/dev/null
start_ma
start_client
phase restart
phase revoke
# Check that the normal HTTP listener coexists with the separate TLS channel.
docker stop -t 25 "$ma" >/dev/null
docker rm "$ma" >/dev/null
sudo python3 - "$tmp/ma/settings.json" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
data = json.loads(p.read_text())
data["core"]["webserver"]["values"]["enable_ssl"] = False
p.write_text(json.dumps(data))
PY
start_ma
phase coexist
echo "Real MA TLS pairing, client/server restart persistence and native revocation passed."
