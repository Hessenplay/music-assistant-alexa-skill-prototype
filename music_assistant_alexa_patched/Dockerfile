# Use the original release image; do not rebuild or fork the MA server.
FROM ghcr.io/music-assistant/server:2.10.15
ARG BUILD_VERSION=2.10.15-p1
ARG BUILD_ARCH
LABEL io.hass.version="${BUILD_VERSION}" \
      io.hass.name="Music Assistant - Alexa Command Patch" \
      io.hass.description="Official Music Assistant with optional Alexa playback command" \
      io.hass.type="addon" \
      io.hass.arch="${BUILD_ARCH}" \
      org.opencontainers.image.source="https://github.com/Hessenplay/music-assistant-alexa-skill-prototype"
COPY apply_patch.py /tmp/ma-alexa-command-patch.py
RUN /app/venv/bin/python /tmp/ma-alexa-command-patch.py && \
    /app/venv/bin/python -m compileall -q -f /app/venv/lib/python*/site-packages/music_assistant/providers/alexa && \
    rm /tmp/ma-alexa-command-patch.py
