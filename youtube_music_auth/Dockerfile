FROM jlesage/firefox:v26.11.3

LABEL org.opencontainers.image.title="YouTube Music Auth Manager (Pilot)" \
      org.opencontainers.image.source="https://github.com/Hessenplay/music-assistant-alexa-skill-prototype"

COPY rootfs/etc/cont-init.d/89-ytmusic-profile.sh /etc/cont-init.d/89-ytmusic-profile.sh
RUN chmod 0755 /etc/cont-init.d/89-ytmusic-profile.sh

# Read Supervisor-resolved options at runtime rather than using legacy Docker env.
RUN apk add --no-cache jq nginx python3
COPY rootfs/usr/local/bin/ytmusic-entrypoint /usr/local/bin/ytmusic-entrypoint
RUN chmod 0755 /usr/local/bin/ytmusic-entrypoint
ENTRYPOINT ["/usr/local/bin/ytmusic-entrypoint"]
CMD ["/init"]

# Mirror HA runtime defaults so standalone CI uses the same restrictions.
ENV KEEP_APP_RUNNING=1 WEB_LISTENING_PORT=5801 WEB_LOCALHOST_ONLY=1 \
    WEB_AUTHENTICATION=1 WEB_AUTHENTICATION_USERNAME=ytmusic \
    WEB_AUTHENTICATION_ALLOW_INSECURE=1 SECURE_CONNECTION=0 VNC_LISTENING_PORT=-1 \
    WEB_HOST_CLIPBOARD_SYNC=0 WEB_FILE_MANAGER=0 WEB_TERMINAL=0 \
    WEB_MICROPHONE=0 WEB_AUDIO=0 WEB_NOTIFICATION=0 CONTAINER_DEBUG=0 \
    FF_OPEN_URL=http://127.0.0.1:5802/
COPY rootfs/etc/ytmusic-ingress.conf /etc/ytmusic-ingress.conf
COPY rootfs/etc/services.d/ytmusic-ingress/run /etc/services.d/ytmusic-ingress/run
RUN chmod 0755 /etc/services.d/ytmusic-ingress/run && \
    mkdir -p /etc/services.d/default && \
    touch /etc/services.d/default/ytmusic-ingress.dep && \
    printf '1\n' > /etc/services.d/ytmusic-ingress/respawn

COPY setup /opt/ytmusic/setup
COPY rootfs/etc/firefox/policies/policies.json /etc/firefox/policies/policies.json
COPY rootfs/etc/services.d/ytmusic-setup/run /etc/services.d/ytmusic-setup/run
RUN chmod 0755 /etc/services.d/ytmusic-setup/run && \
    touch /etc/services.d/default/ytmusic-setup.dep && \
    printf '1\n' > /etc/services.d/ytmusic-setup/respawn
