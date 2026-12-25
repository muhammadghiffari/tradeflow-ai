# Build from the repository root: docker build -f apps/web/Dockerfile -t tradeflow-web .
FROM node:22-bookworm-slim

WORKDIR /app
RUN corepack enable pnpm
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json ./apps/web/
RUN pnpm install --frozen-lockfile

COPY apps/web ./apps/web
# next build writes this address into the app, so it cannot be changed when the container starts
ARG INTERNAL_API_URL=http://api:8888
ENV INTERNAL_API_URL=$INTERNAL_API_URL NEXT_TELEMETRY_DISABLED=1
RUN pnpm --filter web build

USER node
WORKDIR /app/apps/web
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
