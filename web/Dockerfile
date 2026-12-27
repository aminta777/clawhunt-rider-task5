# syntax=docker/dockerfile:1
# 多阶段构建：Node 构建 -> nginx 静态托管（port 80）
# 注意：VITE_* 环境变量在构建时固化进产物；如需指向非默认后端，
# 构建时传入 --build-arg VITE_API_BASE_URL=...（见下）。

FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY . .
ARG VITE_API_BASE_URL=http://localhost:8000
ARG VITE_STAFF_TOKEN=demo-staff-token
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_STAFF_TOKEN=${VITE_STAFF_TOKEN}
RUN npm run build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
