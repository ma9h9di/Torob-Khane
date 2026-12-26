# REGISTRY can point to a Docker Hub mirror where Docker Hub itself is not reachable.
ARG REGISTRY=docker.io
FROM ${REGISTRY}/library/python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=4173
WORKDIR /app
COPY khaneh ./khaneh
COPY public ./public
COPY server.py ./
RUN useradd --system --no-create-home khaneh && chmod -R a+rX /app
USER khaneh
EXPOSE 4173
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 4173), 3).close()"]
CMD ["python", "server.py"]
