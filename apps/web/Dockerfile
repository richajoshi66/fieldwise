# The review workbench as static files behind nginx, which also forwards /v1 to the API.
#   docker build -t fieldwise-web apps/web

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Same-origin by default: nginx forwards /v1 to the API, so no CORS is needed.
ARG VITE_API_URL=""
ENV VITE_API_URL=$VITE_API_URL
RUN npm run build

FROM nginx:1.29-alpine
# Links the image to the repository on GitHub Container Registry, so it shares its access.
LABEL org.opencontainers.image.source="https://github.com/richajoshi66/fieldwise"
# Security fixes released since the base image was built (the publish scan fails without them).
RUN apk upgrade --no-cache
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
# Where the API is, as nginx sees it.
ENV API_UPSTREAM=http://api:8000
EXPOSE 8080
