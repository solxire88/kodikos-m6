# Mosquitto image with the barn config and env-driven password file baked in (edge deploys).
# Build from the repo root: docker build -f modules/infra/Dockerfile .
FROM eclipse-mosquitto:2
COPY modules/infra/mosquitto/mosquitto.conf /etc/barn/mosquitto.conf
COPY modules/infra/mosquitto/docker-entrypoint.sh /usr/local/bin/barn-entrypoint.sh
ENTRYPOINT ["/usr/local/bin/barn-entrypoint.sh"]
