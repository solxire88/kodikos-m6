#!/bin/sh
# Generate the password file from env, then start Mosquitto. Credentials never live in git.
set -eu
: "${MQTT_USERNAME:?MQTT_USERNAME must be set}"
: "${MQTT_PASSWORD:?MQTT_PASSWORD must be set}"
mkdir -p /mosquitto/config /mosquitto/data
cp /etc/barn/mosquitto.conf /mosquitto/config/mosquitto.conf
rm -f /mosquitto/config/passwd
touch /mosquitto/config/passwd
chmod 0700 /mosquitto/config/passwd
mosquitto_passwd -b /mosquitto/config/passwd "$MQTT_USERNAME" "$MQTT_PASSWORD"
chown -R mosquitto:mosquitto /mosquitto/config /mosquitto/data 2>/dev/null || true
exec mosquitto -c /mosquitto/config/mosquitto.conf
