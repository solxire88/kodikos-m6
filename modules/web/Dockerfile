# Build from the repo root: docker build -f modules/web/Dockerfile .
FROM node:22-slim AS build
RUN corepack enable
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY packages/contracts-ts packages/contracts-ts
COPY modules/web modules/web
# Sample data on empty screens (local demo). Pass --build-arg VITE_DEMO_DATA=false to turn it off.
ARG VITE_DEMO_DATA=true
ENV VITE_DEMO_DATA=$VITE_DEMO_DATA
RUN pnpm install --frozen-lockfile --filter web... && pnpm --filter web build

FROM caddy:2
COPY --from=build /app/modules/web/dist /srv
COPY modules/web/Caddyfile /etc/caddy/Caddyfile
COPY modules/web/docker-entrypoint.sh /docker-entrypoint.sh
ENTRYPOINT ["/docker-entrypoint.sh"]
