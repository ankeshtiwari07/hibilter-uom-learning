FROM node:22-alpine AS build
WORKDIR /w
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_BRAND=uom
ENV VITE_BRAND=$VITE_BRAND
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /w/dist /usr/share/nginx/html
