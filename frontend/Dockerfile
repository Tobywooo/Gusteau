FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
RUN BACKEND_ORIGIN=https://example.invalid BACKEND_FUNCTION_KEY=x caddy validate --config /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 8080
