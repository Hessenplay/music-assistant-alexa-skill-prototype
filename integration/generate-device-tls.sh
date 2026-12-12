#!/usr/bin/env bash
# Run offline on an administrator-controlled machine; never in a public CI job.
# Output directory must not already exist. Keep CA key offline.
set -euo pipefail
umask 077
if [ "$#" -ne 2 ]; then
  echo "Usage: bash generate-device-tls.sh <new-output-directory> <DNS-name-or-IPv4>" >&2
  exit 2
fi
out=$1
host=$2
san=$(python3 - "$host" <<'PY'
import ipaddress, re, sys
host = sys.argv[1]
try:
    ip = ipaddress.ip_address(host)
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback:
        raise SystemExit("Use the actual device listener address")
    print("IP:" + str(ip))
except ValueError:
    if len(host) > 253 or not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", x) for x in host.split(".")):
        raise SystemExit("Invalid DNS name")
    print("DNS:" + host)
PY
)
mkdir -- "$out"
cd -- "$out"
openssl req -x509 -newkey rsa:3072 -nodes -days 1825 -sha256 \
  -subj '/CN=Managed Music Pairing Private CA' \
  -addext basicConstraints=critical,CA:TRUE,pathlen:0 \
  -addext keyUsage=critical,keyCertSign,cRLSign \
  -addext subjectKeyIdentifier=hash -keyout ca.key -out ca.crt
openssl req -new -newkey rsa:3072 -nodes -subj '/CN=Managed Music Device' \
  -keyout server.key -out server.csr
printf '%s\n' "subjectAltName=$san" 'extendedKeyUsage=serverAuth' \
  'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature,keyEncipherment' \
  'subjectKeyIdentifier=hash' 'authorityKeyIdentifier=keyid,issuer' > leaf.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -days 397 -sha256 -extfile leaf.ext -out server.crt
case "$san" in IP:*) verify_flag=-verify_ip;; *) verify_flag=-verify_hostname;; esac
openssl verify -x509_strict -purpose sslserver "$verify_flag" "$host" -CAfile ca.crt server.crt
rm server.csr leaf.ext
openssl x509 -in ca.crt -noout -fingerprint -sha256
echo "Keep ca.key offline. Transfer only server.key/server.crt to MA, and ca.crt to the Auth Manager."
