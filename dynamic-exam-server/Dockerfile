# syntax=docker/dockerfile:1
#
# Build from the workspace root:
#   docker build -f dynamic-exam-server/Dockerfile -t ipa-exam-server .

FROM node:22-bookworm-slim AS dependencies

WORKDIR /app/dynamic-exam-server

COPY dynamic-exam-server/package*.json ./
RUN npm ci --omit=dev && npm cache clean --force

FROM node:22-bookworm-slim

ENV NODE_ENV=production
ENV HOST=0.0.0.0
ENV PORT=8781

WORKDIR /app/dynamic-exam-server

COPY --from=dependencies /app/dynamic-exam-server/node_modules ./node_modules
COPY dynamic-exam-server/package*.json ./
COPY dynamic-exam-server/src ./src
COPY dynamic-exam-server/public ./public
COPY dynamic-exam-server/views ./views
COPY experiments/question_screenshots /app/experiments/question_screenshots
COPY experiments/pdf_archive /app/experiments/pdf_archive

EXPOSE 8781

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 CMD node -e "fetch('http://127.0.0.1:' + (process.env.PORT || 8781) + '/health').then((response) => process.exit(response.ok ? 0 : 1)).catch(() => process.exit(1))"

CMD ["node", "src/server.js"]
