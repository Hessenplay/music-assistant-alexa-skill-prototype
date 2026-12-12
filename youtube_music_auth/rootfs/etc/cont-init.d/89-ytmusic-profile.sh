#!/bin/sh
# Persist only this app's dedicated Firefox profile. Do not copy other profiles.
set -eu
if [ "${#WEB_AUTHENTICATION_PASSWORD}" -lt 16 ]; then
    echo "Configure a unique browser access password of at least 16 characters before starting." >&2
    exit 1
fi

uid="${USER_ID:-1000}"
gid="${GROUP_ID:-1000}"
mkdir -p /data /config
if [ ! -e /data/profile ]; then
    if [ -d /config/profile ] && [ ! -L /config/profile ]; then
        mv /config/profile /data/profile
    else
        mkdir -m 0700 /data/profile
    fi
fi
# Fail closed on unexpected profile layout instead of deleting a profile.
if [ ! -d /data/profile ] || [ -L /data/profile ]; then
    echo "Unexpected persistent profile layout." >&2
    exit 1
fi
if [ -L /config/profile ]; then
    if [ "$(readlink /config/profile)" != /data/profile ]; then
        echo "Unexpected profile link." >&2
        exit 1
    fi
elif [ -d /config/profile ]; then
    # The base image may recreate an empty/default directory after a rebuild.
    # Preserve it rather than deleting it.
    if [ -e /config/profile.base ]; then
        echo "Unexpected existing base profile backup." >&2
        exit 1
    fi
    mv /config/profile /config/profile.base
    ln -s /data/profile /config/profile
elif [ -e /config/profile ]; then
    echo "Unexpected profile path." >&2
    exit 1
else
    ln -s /data/profile /config/profile
fi
chmod 0700 /data/profile
chown -R "$uid:$gid" /data/profile

# Provision the dedicated pairing state before the unprivileged setup service starts.
# Do not change the owner or permissions of the shared /data mount.
pairing=/data/managed_pairing
if [ -L "$pairing" ] || { [ -e "$pairing" ] && [ ! -d "$pairing" ]; }; then
    echo "Unexpected persistent pairing layout." >&2
    exit 1
fi
if [ ! -d "$pairing" ]; then
    mkdir -m 0700 "$pairing"
fi
chmod 0700 "$pairing"
chown "$uid:$gid" "$pairing"
if [ -L "$pairing/grant.json" ] || { [ -e "$pairing/grant.json" ] && [ ! -f "$pairing/grant.json" ]; }; then
    echo "Unexpected persistent pairing grant layout." >&2
    exit 1
fi
if [ -f "$pairing/grant.json" ]; then
    chmod 0600 "$pairing/grant.json"
    chown "$uid:$gid" "$pairing/grant.json"
fi

# Supervisor options may be root-only. Copy only the two non-secret TLS
# settings into the private service-owned directory, never the password or token.
# Recreate atomically on every startup; a failed write must prevent startup.
trust_tmp=$(mktemp "$pairing/.trust.XXXXXX")
trap 'rm -f "$trust_tmp"' EXIT
jq -ce '{MA_PAIRING_ORIGIN: (.MA_PAIRING_ORIGIN // ""), MA_PAIRING_CA: (.MA_PAIRING_CA // "")}' /data/options.json > "$trust_tmp"
chmod 0600 "$trust_tmp"
chown "$uid:$gid" "$trust_tmp"
mv -fT "$trust_tmp" "$pairing/trust.json"
trap - EXIT
