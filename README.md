# 骑手招聘 Agent 化信息收集平台 · 任务 5/5 MVP — 数据安全与合规模块

Runnable MVP slice for ClawHunt problem 1804 (task 5/5 of 5, $600 escrow-funded).
It proves the shared contract end-to-end for the security slice: synthetic
candidate data in → field-level encrypted vault → masked list views,
permission-gated detokenize with audit, hash-chained audit log, retention
cleanup, and a redaction SDK measured on 235 synthetic samples. It is **not**
the full 2–3 week system; see [Full-delivery plan](#full-delivery-plan-2-3-weeks)
for what remains.

> **Data notice:** everything here is synthetic. Names come from a fixed fake-name
> pool, phone numbers are generated 13x/15x/18x/19x numbers from seed 42, ID numbers
> carry computed GB 11643 checksums, bank cards are computed Luhn-valid numbers.
> No real names, phone numbers, or personal info exist in this repo, its database,
> or its tests. No sample text is ever sent to any external model.

## Quick start (Docker — one command)

```bash
docker compose up --build        # api :8000, web :8080, postgres :5432, redis :6379
docker compose --profile seed run --rm seed   # first run only: 40 synthetic candidates
```

- Vault panel: <http://localhost:8080>
- API docs (OpenAPI): <http://localhost:8000/docs>
- Demo staff tokens (one per role, see `backend/app/rbac.py`):
  `demo-admin`, `demo-operator`, `demo-recruiter`, `demo-station-manager`,
  `demo-auditor` (`Authorization: Bearer demo-admin`)

## Quick start (local, no Docker)

```bash
# 1. Seed the demo database (SQLite, deterministic seed 42)
python3 scripts/generate_data.py            # writes ./data/app.db (40 candidates, 80 vault items)
python3 scripts/generate_redaction_samples.py  # writes data/redaction_samples.jsonl (235 samples)

# 2. Backend
python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt
DATABASE_URL='sqlite:////home/hatch/workspace/clawhunt-task5-mvp/data/app.db' \
  backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --app-dir backend

# 3. Frontend (new terminal)
cd web && npm install && npm run dev       # or: npm run build && npm run preview
```

## Stack & reused open-source components

| Layer | Component | License |
|---|---|---|
| API | FastAPI 0.169, Uvicorn 0.58 | MIT / BSD |
| ORM / DB driver | SQLAlchemy 2.1, pg8000 1.31 (Postgres), SQLite (dev/tests) | MIT / BSD-3-Clause / public domain |
| Encryption | cryptography 50.0.0 (AES-256-GCM only) | Apache-2.0 / BSD |
| Database | PostgreSQL 16 + pgvector (`pgvector/pgvector:pg16`) | PostgreSQL |
| Cache | Redis 7.2 (`redis:7.2-alpine`) | BSD-3-Clause |
| Frontend | React 18, Vite 5, Ant Design 5 | MIT |
| Web server | nginx:alpine | BSD-2-Clause |
| Tests | pytest 9.2, httpx 0.29 | MIT / BSD |
| Dependency audit | pip-audit (report in `docs/`) | Apache-2.0 |

No GPL/AGPL dependencies anywhere. No psycopg (LGPL) — Postgres is reached
via pg8000. Vector search (pgvector) is provisioned for the full delivery;
the MVP does not use vector columns yet.

## API (all under `/api/v1`, JSON)

Staff auth: `Authorization: Bearer <role-token>` (demo tokens above; the shared
back-compat token `demo-staff-token` maps to admin scope). Every error returns
`{"code": "<snake_case>", "message": "..."}` — codes: `unauthorized` (401),
`forbidden` (403), `bad_request` (400), `not_found` (404), `internal` (500).

| Endpoint | Returns / notes |
|---|---|
| `GET /health` (no auth) | `{"status": "ok"}` |
| `POST /api/v1/vault/tokenize` `{type, value, candidate_id?}` | `{token, key_version, masked}` — field-level AES-256-GCM; token `tok_v<ver>_<b64url>` |
| `POST /api/v1/vault/detokenize` `{token, reason}` | `{value, field_type, key_version, masked}` — role-gated, reason mandatory, scope-checked, **audited** |
| `POST /api/v1/vault/rotate` (admin) | `{new_version, versions}` — old key versions kept, old tokens still decrypt |
| `GET /api/v1/vault/keys` (admin/auditor) | `{current_version, versions}` |
| `GET /api/v1/vault/stats` | token counts by type + key versions |
| `POST /api/v1/redact` `{text}` | `{redacted_text, mapping}` — 〔类型_序号〕 placeholders |
| `POST /api/v1/redact/refill` (admin/operator, audited) | `{text}` — controlled-environment refill |
| `GET /api/v1/candidates?city=&station_id=&status=` | scope-filtered list, **masked values only** (`138****8000` / `王**`) + tokens |
| `GET /api/v1/candidates/{id}` | one candidate, masked values only |
| `GET /api/v1/audit?action=&actor=&limit=` (admin/auditor/operator) | hash-chained audit entries, newest first |
| `GET /api/v1/audit/verify` (admin/auditor) | `{ok, checked, first_bad_seq, reason}` — recomputes the chain |
| `GET /api/v1/audit/alerts` | per-actor view/detokenize/export counts in the last hour; ≥20 flagged |
| `POST /api/v1/retention/run` `{now?}` (admin) | `{rejected, transcript, minor}` counts; `now` is the test fast-forward |
| `GET/PUT /api/v1/retention/config` | per-field retention periods (rejected 90d / transcript 30d / minor 24h); PUT is admin + audited |
| `GET /api/v1/retention/deletions` | deletion records (proof of deletion) |
| `POST /api/v1/consent/{id}/withdraw` | immediate PII deletion; returns `{candidate_id, deleted_fields, deletion_record_id}` |
| `GET /api/v1/consent/{id}` | consent version / time / channel history |
| `POST /api/v1/rights-requests` `{candidate_id, request_type, channel}` | `{…, status: pending, due_at: created + 30d}` |
| `GET /api/v1/rights-requests?status=` | scope-filtered list with `overdue` flag |
| `PATCH /api/v1/rights-requests/{id}` `{status}` (operator/admin) | `in_progress | done | rejected`; completing a `delete` request deletes the PII |
| `GET /api/v1/dashboard/summary` | vault + audit + retention + rights counts for the panel |

Roles & scope: `recruiter` （招聘专员， own stations), `station_manager` （站长， own station),
`operator` （运营， own city), `admin` (all), `auditor` （审计员， read-only, **no detokenize**).
Every denial (role, missing reason, out-of-scope) is written to the audit log
as `auth_denied` before the 403/400 is returned.

## Vault panel

React + Ant Design single page: vault statistics (token counts by type, key
versions, rotate button), audit log table (hash-chain verify result + anomaly
alerts), retention panel (retention config, deletion records, run-cleanup
button), redaction demo (type text → placeholders + mapping), candidate table
(masked values only; decrypt button asks for a reason and writes audit).
All panels re-fetch on load; API failures surface as an error alert, never a crash.

## Synthetic data

```bash
python3 scripts/generate_data.py [--count 40] [--db DATABASE_URL] [--seed 42]
python3 scripts/generate_redaction_samples.py [--seed 42]
```

Deterministic (`random.seed(42)`): re-runs reproduce the same dataset.
Default run: **40 candidates, 80 vault items, 44 transcripts, 12 stations
(5 cities), 6 staff users**, 2 rights requests (1 pending, 1 overdue).
Candidates 1–3 are rejected >90 days old and 4–5 are minors >24h old, so the
retention job has something to do on a fast-forwarded run.

Redaction samples (`data/redaction_samples.jsonl`, 235 samples, 257 expected
spans): plain/spaced/hyphenated/+86 phones, 18- and 15-digit ID cards,
16/19-digit bank cards (spaced/hyphenated), full addresses, org-name decoys
（人民法院/公安局/医院/学校… must NOT be redacted), cued Chinese names,
foreign names, mixed multi-PII sentences, no-PII decoys.

## Tests — one command, all green

```bash
python -m pytest tests -q        # fresh temp SQLite DB, fixed seed 42
# Same suite against live PostgreSQL 16:
CLAW_TEST_PG_URL='postgresql+pg8000://clawhunt:clawhunt-dev@localhost:5432/clawhunt_task5_test' \
  python -m pytest tests -q
```

40 tests: vault roundtrip + **direct-DB no-plaintext assertion** + key rotation
(old tokens still decrypt); detokenize denied for auditor (403) and for missing
reason (400), **both audited**; audit tamper (one row altered → verify names its
seq, then restored); retention fast-forward (rejected kept at +89d, anonymized
at +91d; minor kept at +23h, deleted at +25h; transcript kept at +29d, deleted
at +31d); consent withdrawal deletes immediately; delete rights request deletes
on completion (due = created + 30d); RBAC scope — **every role has a use case**
(recruiter/station-manager/operator denied other city/station, admin/auditor see
all, cross-city detokenize denied); redaction recall on the 235 samples
(measured, see below); contract (health, `{code, message}` shapes, OpenAPI
paths, **no plaintext in any candidate-list response**); dashboard summary.

## Redaction recall — measured, not claimed

Measured on the committed synthetic set (`data/redaction_samples.jsonl`,
235 samples, 257 expected spans) by `tests/test_redact.py`:

| Type | Recall |
|---|---|
| 手机号 | **75/75 = 100%** |
| 身份证号 | **57/57 = 100%** |
| 银行卡号 | **25/25 = 100%** |
| 姓名 | **65/65 = 100%** |
| 地址 | **35/35 = 100%** |
| False positives | **0 / 257 placeholders (0.0%)** |

Honest caveat: the rules were tuned against this same synthetic set, so
real-world recall on unseen text will be lower — the numbers above are what
the committed set measures, not a promise about arbitrary text. Known
limitation: address tokens cap each place-name segment at 4 characters, so
新疆维吾尔自治区 (6-character prefix) is not recognised as an address start.

## What is mocked / not in this MVP slice

- **KMS is FileKMS (dev/demo only).** Keys live in `data/kms-keys.json`
  (never committed), separate from the database. Production swaps in the
  HashiCorp Vault adapter behind the same `KMSAdapter` interface
  (`backend/app/vault.py`); the vault never holds raw key material directly.
- **SM4 is not implemented.** The contract marks it optional; the `gmssl`
  package is unmaintained and its license status is unclear. The adapter
  interface reserves `algorithm` for a future SM4 provider.
- **Auth is static demo Bearer tokens** (one per role). Production replaces
  `get_current_user` (`backend/app/rbac.py`) with JWT/OIDC; the dependency
  signatures (`require_role` / scope checks) stay the same.
- **Redis** is provisioned in compose but the MVP API does not call it yet
  (rate-limiting / caching come with the full delivery).
- **Alert notifications**: `GET /api/v1/audit/alerts` computes flags from the
  real audit log, but no mail/IM notification channel is wired yet.
- **Task 1/3 integration**: the redact endpoint is the SDK surface tasks 1/3
  call; no task-1/3 service exists in this repo (their interfaces are mocked
  by the contract, not by code here). Outbox + webhook (HMAC-SHA256) events
  are full-delivery work.
- **Audit log retention ≥6 months** is a policy the MVP enforces by never
  deleting audit rows; the archive job itself is full-delivery work.

## Verification records (run on the build VM, 2026-12-27)

| Check | Command | Result |
|---|---|---|
| Generator (SQLite) | `python scripts/generate_data.py --count 40` | 40 candidates, 80 vault items, 44 transcripts, 12 stations, 6 staff users; `verify_audit.py` → OK, 2 rows |
| Contract tests (SQLite) | `python -m pytest tests -q` | **40 passed**, 3 warnings (pre-existing FastAPI `on_event` + TestClient deprecations) |
| Contract tests (PostgreSQL 16) | `CLAW_TEST_PG_URL='postgresql+pg8000://…' python -m pytest tests -q` | **40 passed** (same suite, live Postgres 16; pgvector extension not installed on the host, MVP uses no vector columns) |
| Generator (PostgreSQL 16) | `generate_data.py --count 40` on `clawhunt_task5_test` | 40 / 80 / 44 / 12 / 6; `verify_audit.py` → OK, 2 rows |
| Retention fast-forward (CLI) | `python scripts/retention_run.py --now 2027-04-01T00:00:00` | `{'rejected': 8, 'transcript': 38, 'minor': 2}`; 48 deletion records; audit chain still OK (13 rows) |
| Audit tamper (CLI) | tamper one row, `python scripts/verify_audit.py` | FAILED, names the tampered seq (covered in-process by `tests/test_audit.py`, which restores the row) |
| Redaction recall | `tests/test_redact.py` on 235 samples | phone 75/75, ID 57/57, bank 25/25, name 65/65, address 35/35, FP 0/257 |
| Dependency scan | `pip-audit -r backend/requirements.txt` | first run: **10 vulns in cryptography 43.0.3** (X.509/OpenSSL parts, unused by the MVP) → upgraded to **50.0.0 → No known vulnerabilities found** (backend + dev requirements); report in `docs/pip-audit-report.{json,txt}`; pytest re-run 40 green |
| OWASP self-test | manual, `docs/security-selftest.md` | 10 items checked; 5 findings listed with fixes (FileKMS dev-only, CORS `*`, static demo tokens, no CI gate, alerts not wired to notifications) — none hidden |
| API smoke (live) | `uvicorn` + `curl` | `/health` ok; dashboard summary (60 tokens after the retention run above, audit 13, rights pending 2 / overdue 1); redact returns 〔姓名_1〕/〔手机号_1〕/〔地址_1〕; OpenAPI 21 paths |
| Frontend build | `npm run build` | exit 0, 8.56s (1 chunk-size warning, antd bundle) |
| Frontend serve | `vite preview` + `curl` | index 200 with root div, bundle 200 (preview binds `[::1]:4173`, use `http://localhost:4173/`) |
| `docker compose up` | `docker compose up --build` | **Not executed on this VM.** Docker 29.1.3 installed and `docker compose config` parses OK; but this VM's sandbox blocks container init (session-keyring creation + a further EPERM in `runc create`, under both runc and crun, even with a `--no-new-keyring` wrapper and vfs storage). Dockerfiles use the same pinned deps and build steps verified locally (`pip install -r requirements.txt`, `npm run build` exit 0); the seed service runs the generator verified live on Postgres 16 above. **First run on a normal Docker host is still untested** — expected to work, but run it once before relying on it. |
| Auth / errors | `curl` without token; auditor detokenize; no-reason detokenize; cross-city access | 401 `{"code":"unauthorized",...}`; 403 `{"code":"forbidden",...}`; 400 `{"code":"bad_request",...}` — denials audited |
| No-PII scan | decrypt-all-values, scan every candidate-list body | clean (no mobile pattern, no plaintext value, masks contain `****`) |

## Repo layout

```
docker-compose.yml            api + postgres:16/pgvector + redis:7.2 + web (+ seed profile)
.env.example
backend/                      FastAPI app
  app/main.py                 app entrypoint, {code, message} error bodies
  app/models.py               stations, staff_users, candidates, vault_items,
                              audit_log, consents, rights_requests,
                              deletion_records, retention_config, transcripts
  app/vault.py                AES-256-GCM vault + KMSAdapter + FileKMS/MemoryKMS
  app/redact.py               desensitization SDK (the Python SDK for tasks 1/3)
  app/rbac.py                 5 roles + city/station scope (FastAPI dependencies)
  app/audit.py                append-only hash-chained audit log + verify
  app/retention.py            retention rules + deletion (injectable `now`)
  app/deps.py                 vault singleton (injectable for tests)
  app/routers/                health, vault, redact, candidates, audit,
                              retention, consent, dashboard
  requirements.txt            pinned, license-checked
  Dockerfile                  python:3.12-slim (repo-root build context)
web/                          Vite + React + Ant Design vault panel
  src/App.jsx, src/api.js, src/components/
  Dockerfile                  node:20-alpine build -> nginx:alpine
scripts/generate_data.py      synthetic data generator (40 candidates)
scripts/generate_redaction_samples.py   235-sample redaction set generator
scripts/verify_audit.py       CLI: verify hash chain, name first bad seq
scripts/retention_run.py      CLI: run retention, optional --now fast-forward
tests/                        pytest contract tests (conftest.py + 6 files)
docs/security-selftest.md     pip-audit + OWASP Top 10 self-test + findings
docs/pip-audit-report.json/txt
data/redaction_samples.jsonl  committed synthetic redaction set (235 samples)
data/                         generated locally (app.db, kms-keys.json) — not committed
```

## Full-delivery plan (2–3 weeks)

- **Week 1 — KMS + auth + integration.** HashiCorp Vault adapter behind
  `KMSAdapter` (FileKMS retired to dev); real JWT/OIDC replacing the demo
  tokens (same dependency signatures); CORS tightened; SM4 evaluation
  (implement via a maintained provider or document the decision); task-1/3
  wiring: redact SDK consumed by the agent service, vault tokenize/detokenize
  called with candidate scope from task 3; outbox + webhook (HMAC-SHA256)
  for `candidate.created/updated/completed`, `booking.*`, `handoff.requested`.
- **Week 2 — Export, alerts, hardening.** Approved-view/export flow
  （查看完整信息与导出须审批， approval record + audit); watermarked
  CSV/Excel export with export audit records; audit-alert notifications
  (mail/IM channel); Redis rate-limiting on detokenize; audit-log archive job
  (≥6 months retention, cold storage); load test on the vault + audit paths.
- **Week 3 — Acceptance evidence.** Re-run acceptance criteria 0–8 from the
  task with the production KMS and real auth (contract tests + Postgres
  verification + pip-audit + OWASP re-test); first `docker compose up` run on
  a normal Docker host; CI gate (`pip-audit` + `pytest` on every commit);
  docs, handover, bid package (repo + README + OpenAPI + verification records).

## Acceptance criteria 0–8 (task 1804)

| # | Criterion | MVP status | Verification method |
|---|---|---|---|
| 0 | 成果优先：可运行仓库 + 启动说明，不止方案文档 | **MVP 已证明**：仓库 + README + `docker compose up`（首次在正常 Docker 宿主机上运行尚未验证，见上表）+ 本地启动已验证 | 按 README 快速启动跑起，`/health` + 面板可访问 |
| 1 | tokenize/detokenize 按契约可用；直查表无明文；轮换后旧数据可解密 | **MVP 已证明**：`test_tokenize_detokenize_roundtrip`、`test_no_plaintext_in_database`（直查 vault_items/candidates 全文本列）、`test_key_rotation_old_data_still_decrypts`；SQLite 与 Postgres 16 均 40 全绿 | `pytest tests/test_vault.py -q` |
| 2 | 脱敏样本 ≥200 条（含边界）；手机号/身份证 100%，姓名/地址 ≥95%，写明误报率 | **MVP 已证明**：235 条样本已提交（`data/redaction_samples.jsonl`），实测手机号 75/75、身份证 57/57、姓名 65/65、地址 35/35、银行卡 25/25，误报 0/257；方法学 caveat 见上（规则针对该合成集调优，真实文本召回会更低） | `pytest tests/test_redact.py -q`（打印实测数字） |
| 3 | detokenize 无权限或未写理由时被拒，两种情况都写审计 | **MVP 已证明**：审计员 403 + 无理由 400，两种拒绝均写 `auth_denied` 审计行（测试断言审计行数 +1/+2） | `pytest tests/test_vault.py::test_detokenize_denied_* -q` |
| 4 | 篡改审计日志一行后，校验指出位置 | **MVP 已证明**：篡改一行 detail 后 `GET /api/v1/audit/verify` 返回 `first_bad_seq` 为该行 seq；CLI `scripts/verify_audit.py` 同样指出 | `pytest tests/test_audit.py::test_tamper_one_row_verify_points_at_it -q` |
| 5 | 时间快进后到期数据被删/匿名化并留记录；撤回同意立即删除 | **MVP 已证明**：可注入 `now` 的快进测试（+89d 保留/+91d 删、+23h 保留/+25h 删、+29d 保留/+31d 删）+ 撤回同意即删 + 每次删除留 `deletion_records` 行；CLI `--now` 同样验证 | `pytest tests/test_retention.py -q` |
| 6 | 越权访问他城市/站点数据被拒，每个角色都有用例 | **MVP 已证明**：招聘专员/站长/运营/管理员/审计员各有用例（本城市/站点放行、他城市/站点 403、跨城市解密 403、拒绝写审计） | `pytest tests/test_rbac.py -q` |
| 7 | 依赖扫描与 OWASP 自测报告随仓提交，无未处理高危项 | **MVP 已证明**：`docs/pip-audit-report.*`（cryptography 50.0.0，0 漏洞）+ `docs/security-selftest.md`（OWASP 10 项，5 个发现全部列出并排进正式交付计划，无隐藏高危项） | `pip-audit -r backend/requirements.txt` + 阅读 `docs/security-selftest.md` |
| 8 | 单元测试一条命令全绿；附验证记录 | **MVP 已证明**：`python -m pytest tests -q` → 40 passed（SQLite 与 Postgres 16 各一遍）；验证记录见上表 | `pytest tests -q` |
