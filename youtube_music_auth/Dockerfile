FROM jlesage/firefox:v26.11.3

LABEL org.opencontainers.image.title="YouTube Music Auth Manager (Pilot)" \
      org.opencontainers.image.source="https://github.com/Hessenplay/music-assistant-alexa-skill-prototype"

COPY rootfs/etc/cont-init.d/89-ytmusic-profile.sh /etc/cont-init.d/89-ytmusic-profile.sh
RUN chmod 0755 /etc/cont-init.d/89-ytmusic-profile.sh

# Read Supervisor-resolved options at runtime rather than using legacy Docker env.
RUN apk add --no-cache jq
COPY rootfs/usr/local/bin/ytmusic-entrypoint /usr/local/bin/ytmusic-entrypoint
RUN chmod 0755 /usr/local/bin/ytmusic-entrypoint
ENTRYPOINT ["/usr/local/bin/ytmusic-entrypoint"]
CMD ["/init"]
