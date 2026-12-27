# 数据安全与合规（任务 5/5 MVP）前端

React 18 + Vite 5 + Ant Design 5（均为 MIT 协议），仅用 `fetch` 调用后端，无 axios。

面板：保险箱统计（Token 数、密钥版本、轮换按钮）、审计日志表（哈希链校验结果 +
异常告警）、保留与删除（保留期配置、删除记录、一键清理）、脱敏演示、候选人表
（仅掩码值，解密需写理由并写审计）。

## 运行

```bash
cp .env.example .env   # 按需修改 VITE_API_BASE_URL / VITE_STAFF_TOKEN
npm install
npm run dev            # http://localhost:5173
npm run build          # 产物在 dist/
npm run preview        # http://localhost:4173
```

## API

- 后端地址：`VITE_API_BASE_URL`，默认 `http://localhost:8000`（绝对地址，**不走 dev proxy**，
  因此 `vite preview` 与 Docker 镜像同样可用）。
- 每个请求带 `Authorization: Bearer <VITE_STAFF_TOKEN>`（默认 `demo-admin`）。
- 后端错误体 `{"code": "...", "message": "..."}`：非 2xx 时在页面顶部以 Alert + message
  展示 `message`，不崩溃。
- 列表只返回掩码值（138****8000 / 王**）与 Token，不含明文；解密需理由并写审计。

## Docker

```bash
docker build -t clawhunt-vault-panel . \
  --build-arg VITE_API_BASE_URL=http://localhost:8000
docker run -p 8080:80 clawhunt-vault-panel
```
