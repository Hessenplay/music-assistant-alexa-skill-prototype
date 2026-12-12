#!/usr/bin/env bash
# Full p3.1 image, actual entrypoint and synthetic state; no HA credentials.
set -euo pipefail
tmp=$(mktemp -d)
net=p3-startup-smoke
name=ma-p3-smoke
cleanup() {
  local rc=$?
  if [ "$rc" -ne 0 ]; then docker logs --tail 80 "$name" 2>&1 || true; fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  sudo rm -rf "$tmp"
}
trap cleanup EXIT
mkdir "$tmp/data"
printf '%s\n' '{"core":{"discovery":{"domain":"discovery","values":{"zeroconf_interfaces":"all","upnp_network_scan":false}},"webserver":{"domain":"webserver","values":{"bind_ip":"0.0.0.0","bind_port":8095,"enable_ssl":false}}}}' > "$tmp/data/settings.json"
printf '%s\n' '{"log_level":"info","safe_mode":true,"managed_pairing_enabled":true,"managed_pairing_bind":"172.30.32.5"}' > "$tmp/data/options.json"
docker network create --internal --subnet 172.30.32.0/24 "$net"
start() {
  docker run -d --name "$name" --network "$net" --ip 172.30.32.5 -v "$tmp/data:/data" ma-p3-candidate:ci --safe-mode
}
check() {
  docker exec -i "$name" /app/venv/bin/python - <<'PY'
import ssl,time,urllib.request,urllib.error
from pathlib import Path
tls=Path("/data/managed_pairing_tls")
deadline=time.monotonic()+120
while time.monotonic()<deadline:
    try:
        ctx=ssl.create_default_context(cafile=str(tls/"ca.crt"))
        with urllib.request.urlopen("http://127.0.0.1:8095/info",timeout=3) as r:
            assert r.status==200
        req=urllib.request.Request("https://172.30.32.5:8449/managed-music/v1/status",data=b"{}",headers={"Content-Type":"application/json"})
        try:
            urllib.request.urlopen(req,context=ctx,timeout=3)
        except urllib.error.HTTPError as error:
            assert error.code==401
        else:
            raise AssertionError("Unscoped request was not rejected")
        assert (tls/"ca.key").stat().st_mode & 0o777==0o600
        assert (tls/"server.key").stat().st_mode & 0o777==0o600
        print("Full patched MA starts with HTTP and automatically generated TLS")
        break
    except (OSError,ValueError):
        time.sleep(2)
else:
    raise AssertionError("Full MA startup failed")
PY
}
start
check
first=$(sudo sha256sum "$tmp/data/managed_pairing_tls/ca.crt")
docker stop -t 25 "$name" >/dev/null
docker rm "$name" >/dev/null
start
check
test "$first" = "$(sudo sha256sum "$tmp/data/managed_pairing_tls/ca.crt")"
echo "Local CA identity persists across production-shaped container restart"
