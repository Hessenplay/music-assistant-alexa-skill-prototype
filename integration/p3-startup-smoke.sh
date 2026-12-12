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
mkdir "$tmp/data" "$tmp/share"
# Exercise the real guarded first-start import with a synthetic HA backup.
# The target starts empty except for Supervisor options. Never forge the marker.
python3 - "$tmp/share/ma-alexa-migration.tar" <<'PY'
import io, json, sqlite3, sys, tarfile, tempfile
from pathlib import Path
slug = "d5369777_music_assistant"
settings = {"core":{"discovery":{"domain":"discovery","values":{"zeroconf_interfaces":"all","upnp_network_scan":False}},"webserver":{"domain":"webserver","values":{"bind_ip":"0.0.0.0","bind_port":8095,"enable_ssl":False}}}}
def add(archive, name, data):
    item = tarfile.TarInfo(name)
    item.size = len(data)
    item.mode = 0o600
    archive.addfile(item, io.BytesIO(data))
with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp)/"library.db"
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA user_version=0")
        conn.execute("VACUUM")
    inner = io.BytesIO()
    with tarfile.open(fileobj=inner, mode="w:gz") as archive:
        add(archive,"data/settings.json",json.dumps(settings).encode())
        add(archive,"data/library.db",db.read_bytes())
    with tarfile.open(sys.argv[1],"w") as archive:
        add(archive,"backup.json",json.dumps({"addons":[{"slug":slug,"version":"2.10.15"}]}).encode())
        add(archive,slug+".tar.gz",inner.getvalue())
PY
printf '%s\n' '{"log_level":"info","safe_mode":true,"managed_pairing_enabled":true,"managed_pairing_bind":"172.30.32.5"}' > "$tmp/data/options.json"
docker network create --internal --subnet 172.30.32.0/24 "$net"
start() {
  docker run -d --name "$name" --network "$net" --ip 172.30.32.5 -v "$tmp/data:/data" -v "$tmp/share:/share:ro" ma-p3-candidate:ci --safe-mode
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
        assert Path("/data/.ma-alexa-import-complete").is_file()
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
# The second startup must succeed without access to the migration archive.
rm "$tmp/share/ma-alexa-migration.tar"
first=$(sudo sha256sum "$tmp/data/managed_pairing_tls/ca.crt")
docker stop -t 25 "$name" >/dev/null
docker rm "$name" >/dev/null
start
check
test "$first" = "$(sudo sha256sum "$tmp/data/managed_pairing_tls/ca.crt")"
echo "Local CA identity persists across production-shaped container restart"
