# The React app built once, then served by nginx. nginx also forwards /api to the backend, so the
# browser talks to a single address and needs no CORS.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# an empty VITE_API_URL keeps the requests relative: /api/v1/... on the same host
RUN npm run build

# the unprivileged variant: no root, so the container can drop every capability
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1
