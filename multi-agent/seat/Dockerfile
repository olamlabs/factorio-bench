FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git procps python3 python3-pip python3-venv ripgrep \
    x11-utils x11-xserver-utils x11-xkb-utils xdotool scrot xclip \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m pip install -q --break-system-packages python-xlib==0.33 \
    && userdel -r ubuntu \
    && useradd --create-home --uid 1000 agent
COPY --chmod=0755 scrot /usr/local/bin/scrot
RUN printf 'export DISPLAY=:99\n' > /etc/profile.d/display.sh
ENV DISPLAY=:99
WORKDIR /home/agent
