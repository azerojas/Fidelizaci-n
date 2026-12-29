FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f AS build
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages/ui/package.json packages/ui/
COPY apps/customer-pwa/package.json apps/customer-pwa/
COPY apps/business-panel/package.json apps/business-panel/
COPY tests/e2e/package.json tests/e2e/
RUN npm ci --no-audit --no-fund --workspace @fidelizacion/customer-pwa --workspace @fidelizacion/business-panel --workspace @fidelizacion/ui
COPY packages/ui packages/ui
COPY apps apps
ENV GATEWAY_URL=http://backend:8090 NEXT_TELEMETRY_DISABLED=1
RUN npm run build --workspace @fidelizacion/customer-pwa && npm run build --workspace @fidelizacion/business-panel

FROM node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f
RUN apk upgrade --no-cache && rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /opt/yarn*
WORKDIR /app
ENV NODE_ENV=production HOSTNAME=0.0.0.0 NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /app/apps/customer-pwa/.next/standalone ./customer-pwa
COPY --from=build --chown=node:node /app/apps/customer-pwa/.next/static ./customer-pwa/apps/customer-pwa/.next/static
COPY --from=build --chown=node:node /app/apps/customer-pwa/public ./customer-pwa/apps/customer-pwa/public
COPY --from=build --chown=node:node /app/apps/business-panel/.next/standalone ./business-panel
COPY --from=build --chown=node:node /app/apps/business-panel/.next/static ./business-panel/apps/business-panel/.next/static
COPY scripts/local_frontend.mjs ./
USER node
CMD ["node", "local_frontend.mjs"]
