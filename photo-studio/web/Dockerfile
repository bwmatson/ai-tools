# Build context: the repo root (see docker-compose.yml).
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages/photo-core/package.json packages/photo-core/
COPY photo-studio/web/package.json photo-studio/web/
RUN npm ci --workspace=photo-studio-web
COPY packages/photo-core/ packages/photo-core/
COPY photo-studio/web/ photo-studio/web/
RUN npm run build --workspace=photo-studio-web

FROM nginx:alpine
COPY --from=build /app/photo-studio/web/dist /usr/share/nginx/html
COPY photo-studio/web/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 7710
