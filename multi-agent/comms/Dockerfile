FROM python:3.12-slim
COPY server.py /opt/comms/server.py
HEALTHCHECK --interval=2s --start-period=30s CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"]
ENTRYPOINT ["python3", "/opt/comms/server.py"]
