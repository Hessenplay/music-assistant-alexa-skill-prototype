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
