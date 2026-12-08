ARG FACTORIO_BASE_IMAGE=factorio-world:2.0.77
FROM ${FACTORIO_BASE_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends x11-utils x11-xserver-utils x11-xkb-utils curl git procps scrot xclip && rm -rf /var/lib/apt/lists/* && python3 -m pip install -q --break-system-packages python-xlib==0.33
RUN useradd --create-home --uid 1000 agent && useradd --create-home --uid 1001 game && install -d -o game -g game -m 0700 /var/game
COPY --chown=game:game game/ /var/game/
COPY --chown=game:game world/ /var/game/world/
COPY make-world.sh start.sh clock.py console.py display.py /opt/task/
COPY stage-scenario.py /opt/task/
USER game
RUN python3 /opt/task/stage-scenario.py
RUN sh /opt/task/make-world.sh
USER root
ENV DISPLAY=:99
WORKDIR /home/agent
HEALTHCHECK --interval=2s --timeout=5s --start-period=1h --retries=3 CMD ["test", "-f", "/var/game/ready"]
ENTRYPOINT ["/bin/sh", "/opt/task/start.sh"]
CMD ["sleep", "infinity"]
