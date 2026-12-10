# Use the original release image; do not rebuild or fork the MA server.
FROM ghcr.io/music-assistant/server:2.10.15
ARG BUILD_VERSION=2.10.15-p3-exp1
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

COPY apply_recovery.py /tmp/apply_recovery.py
COPY apply_diagnostics.py /tmp/apply_diagnostics.py
COPY apply_strict_provider.py /tmp/apply_strict_provider.py
RUN /app/venv/bin/python /tmp/apply_strict_provider.py && \
    /app/venv/bin/python -m compileall -q -f /app/venv/lib/python*/site-packages/music_assistant/controllers/player_queues /app/venv/lib/python*/site-packages/music_assistant/controllers/streams && \
    rm /tmp/apply_recovery.py /tmp/apply_diagnostics.py /tmp/apply_strict_provider.py

COPY import_backup.py /usr/local/lib/ma-alexa-import.py
COPY entrypoint.sh /usr/local/bin/ma-alexa-patched-entrypoint.sh
RUN chmod 755 /usr/local/bin/ma-alexa-patched-entrypoint.sh && \
    /app/venv/bin/python -m py_compile /usr/local/lib/ma-alexa-import.py
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/usr/local/bin/ma-alexa-patched-entrypoint.sh", "--data-dir", "/data", "--cache-dir", "/data/.cache"]
