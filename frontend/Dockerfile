# --- DocuMind frontend ---
# Multi-stage build: compile the Vite/React/TS app to static assets, then
# serve them with a minimal nginx image. VITE_API_URL is a *build-time*
# Vite env var (baked into the compiled JS, like every Vite app) — passed
# via a build ARG, not a runtime secret; it's just the backend's public
# URL, never anything sensitive (see frontend/src/api/client.ts).

FROM node:20-alpine AS build
WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm install

COPY . .

ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.27-alpine AS production
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -q -O- http://localhost:80/ || exit 1

# nginx's own image already runs its worker processes as an unprivileged
# user by default (nginx:1.27-alpine's master process starts as root only
# to bind port 80, a standard and safe pattern for this image).
CMD ["nginx", "-g", "daemon off;"]
