"""Translate opt-in Supervisor app options into isolated pairing runtime settings."""
import ipaddress
import json
import os
from pathlib import Path
import stat
import sys
import subprocess
from managed_pairing_tls import ensure_tls

KEYS = ("MA_MANAGED_PAIRING_ENABLED", "MA_MANAGED_PAIRING_INGRESS_ENABLED",
        "MA_MANAGED_DEVICE_ENABLED", "MA_MANAGED_DEVICE_BIND", "MA_MANAGED_DEVICE_PORT",
        "MA_MANAGED_DEVICE_CERT", "MA_MANAGED_DEVICE_KEY")

def private_file(path, *, secret=False):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Unexpected certificate file type")
    if secret and (st.st_mode & 0o077):
        raise ValueError("Private key permissions must be restricted")
    return str(path)

def configure(options, env, tls_dir=Path("/data/managed_pairing_tls")):
    clean = {k: v for k, v in env.items() if k not in KEYS}
    if options.get("managed_pairing_enabled") is not True:
        return clean
    address = ipaddress.ip_address(options.get("managed_pairing_bind", ""))
    if address.is_unspecified or address.is_multicast or address.is_loopback:
        raise ValueError("Explicit non-loopback unicast bind address required")
    ensure_tls(tls_dir, str(address))
    st = tls_dir.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o077:
        raise ValueError("TLS directory must be private")
    cert = private_file(tls_dir / "server.crt")
    key = private_file(tls_dir / "server.key", secret=True)
    return {**clean, "MA_MANAGED_PAIRING_ENABLED":"1", "MA_MANAGED_PAIRING_INGRESS_ENABLED":"1",
            "MA_MANAGED_DEVICE_ENABLED":"1", "MA_MANAGED_DEVICE_BIND":str(address),
            "MA_MANAGED_DEVICE_PORT":"8449", "MA_MANAGED_DEVICE_CERT":cert,
            "MA_MANAGED_DEVICE_KEY":key}

def main():
    options = Path("/data/options.json")
    env = dict(os.environ)
    if options.exists():
        try:
            env = configure(json.loads(options.read_text()), env)
        except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
            env = {k:v for k,v in env.items() if k not in KEYS}
            print("Managed pairing configuration invalid; optional feature disabled", flush=True)
    # Standalone deployments without Supervisor options may set explicit env.
    os.execve("/usr/local/bin/entrypoint.sh",
              ["/usr/local/bin/entrypoint.sh", *sys.argv[1:]], env)

if __name__ == "__main__":
    main()
