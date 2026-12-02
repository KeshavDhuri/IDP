# Stage 1: Build optimized static production bundle
FROM node:20.18.1-alpine AS builder

WORKDIR /build

COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY index.html vite.config.js tailwind.config.js postcss.config.js ./
COPY src ./src

ARG VITE_API_URL=/api/v1
ARG VITE_ROOT_URL=/api/v1/system
ENV VITE_API_URL=${VITE_API_URL} \
    VITE_ROOT_URL=${VITE_ROOT_URL}

RUN npm run build

# Stage 2: Unprivileged Nginx static server + same-origin API reverse proxy
FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY --chown=101:101 nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder --chown=101:101 /build/dist /usr/share/nginx/html

USER 101

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/nginx-health || exit 1
