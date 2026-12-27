# 安全自测报告（任务 5/5 MVP）

日期：2026-12-27 · 范围：本仓库后端（FastAPI）+ 前端（React）+ 依赖。
方法：手工检查 + `pip-audit` + 自动化测试（`pytest tests -q`，40 个测试）。
**不是第三方渗透测试**（任务明确不含等保测评与第三方渗透测试，发单方另行安排）。

## 1. 依赖漏洞扫描

命令：`backend/.venv/bin/pip-audit -r backend/requirements.txt`
（完整 JSON 见 `docs/pip-audit-report.json`，文本见 `docs/pip-audit-report.txt`）

| 时间 | 结果 |
|---|---|
| 首次扫描（cryptography 43.0.3） | 10 个已知漏洞，全部在 cryptography 的 X.509 证书验证 / 内嵌 OpenSSL 部分（PYSEC-2026-1284、PYSEC-2026-2141、PYSEC-2026-35、PYSEC-2026-3553、PYSEC-2026-3554、GHSA-537c-gmf6-5ccf 等）。MVP 只用 `AESGCM`，不走 X.509 路径，但仍按“无未处理高危项”升级处理。 |
| 升级后（cryptography 50.0.0） | **No known vulnerabilities found**（后端 requirements 与 dev requirements 均为 0） |

修复：`cryptography 43.0.3 → 50.0.0`（Apache-2.0/BSD，许可证不变），复扫干净后复跑 pytest 40 全绿。

## 2. OWASP Top 10（2021）自测

| # | 风险 | 自测结果 |
|---|---|---|
| A01 | 失效的访问控制 | 通过。RBAC 五角色 + 城市/站点数据范围以 FastAPI 依赖项实现；`tests/test_rbac.py` 每个角色都有越权用例（成都招聘专员访问重庆/他站点被拒 403，审计员只读）；拒绝均写审计（`auth_denied`）。 |
| A02 | 加密机制失效 | 通过（MVP 范围内）。字段级 AES-256-GCM（cryptography），96 位随机 nonce，密钥与数据分离（FileKMS 文件）；直查表断言无明文（`test_no_plaintext_in_database`）；密钥轮换后旧数据可解密（`test_key_rotation_old_data_still_decrypts`）。**发现 1**：FileKMS 仅供开发/演示，生产必须换 HashiCorp Vault 适配层（接口已留好，见 `backend/app/vault.py` 的 `KMSAdapter`）。 |
| A03 | 注入 | 通过。全部查询走 SQLAlchemy ORM 参数化；仓库内无手写 SQL 拼接（`grep` 可验）。 |
| A04 | 不安全设计 | 通过。保留期默认（未录用 90 天/对话 30 天/未成年 24 小时）+ 撤回同意即删 + 删除留记录，均有快进时间测试覆盖。 |
| A05 | 安全配置错误 | **发现 2**：CORS 为 `allow_origins=["*"]`（本地开发便利），生产部署必须收紧到指定域名；错误体统一 `{code, message}`，不泄露堆栈。 |
| A06 | 易受攻击的过时组件 | 通过。pip-audit 0 漏洞（上表）；依赖全部 pin 版本。 |
| A07 | 身份认证失效 | **发现 3**：MVP 用静态演示 Bearer token（每角色一个），无 JWT/OIDC、无防暴力破解、无过期机制——仅供演示与验收，生产必须替换为真实身份提供方（`backend/app/rbac.py` 的 `get_current_user` 是唯一的替换点，依赖签名不变）。 |
| A08 | 软件与数据完整性失效 | 部分通过。依赖全部 pin 版本；**发现 4**：尚无 CI，pip-audit 与测试未接入自动门禁——正式交付第 3 周补 CI（每次提交跑 `pip-audit` + `pytest`）。 |
| A09 | 安全日志与监控失效 | 通过。审计日志只追加、哈希链防篡改（篡改一行即指出 seq，`tests/test_audit.py`）；异常告警端点 `GET /api/v1/audit/alerts`（单人 1 小时内 ≥20 次查看/解密/导出即 flagged，阈值可配）。**发现 5**：告警目前只返回列表，未接通知渠道（邮件/企微）——正式交付第 2 周接入。 |
| A10 | 服务端请求伪造 | 不适用。MVP 无任何服务端对外请求（不调外部模型、不拉取外部 URL）。 |

## 3. 未处理项汇总（诚实口径）

| # | 内容 | 状态 |
|---|---|---|
| 1 | FileKMS 仅供开发，生产换 HashiCorp Vault 适配层 | 正式交付第 1 周 |
| 2 | CORS `*`，生产收紧 | 正式交付部署时 |
| 3 | 静态演示 token，生产换 JWT/OIDC + 过期 + 防暴力破解 | 正式交付第 1–2 周 |
| 4 | 无 CI 门禁（pip-audit + pytest 自动跑） | 正式交付第 3 周 |
| 5 | 审计告警未接通知渠道 | 正式交付第 2 周 |
| 6 | SM4 未实现（契约标注“可选”，`gmssl` 维护与许可证状态不明） | 正式交付评估后决定 |
| 7 | 第三方渗透测试 / 等保测评 | 任务明确不含，发单方另行安排 |

以上 7 项均不是“已扫描无高危”的粉饰：pip-audit 报告随仓可查，OWASP 自测逐项写明通过/发现，未处理项全部列在正式交付计划里。
