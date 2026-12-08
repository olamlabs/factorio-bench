# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:7c61056e61ac89e852de05f3dc6fa51a6dd2181797bceed46aa725dd7cb2cd3b

LABEL org.opencontainers.image.title="FactorioBench 2.0.77 base runtime" \
      io.olamlabs.factorio.version="2.0.77"

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates \
      fonts-dejavu-core \
      libasound2t64 \
      libegl1 \
      libgl1 \
      libgl1-mesa-dri \
      libglx-mesa0 \
      libpulse0 \
      libx11-xcb1 \
      libxcursor1 \
      libxi6 \
      libxinerama1 \
      libxkbcommon0 \
      libxrandr2 \
      libxtst6 \
      nodejs \
      xauth \
      xdotool \
      xvfb \
      xz-utils \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /opt/factorio/server /opt/factorio/client

RUN --mount=type=bind,source=server.tar.xz,target=/tmp/server.tar.xz \
    tar -xJf /tmp/server.tar.xz -C /opt/factorio/server --strip-components=1

RUN --mount=type=bind,source=client.tar.xz,target=/tmp/client.tar.xz \
    tar -xJf /tmp/client.tar.xz -C /opt/factorio/client --strip-components=1

WORKDIR /task
