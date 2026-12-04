# Migration runner image: dbmate with this module's migrations baked in.
# Build from the repo root: docker build -f modules/db/Dockerfile .
FROM ghcr.io/amacneil/dbmate:2
COPY modules/db/migrations /db/migrations
ENTRYPOINT ["dbmate", "--migrations-dir", "/db/migrations", "--no-dump-schema"]
CMD ["--wait", "up"]
