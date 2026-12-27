// API client for the ClawHunt task 5/5 MVP backend.
// Contract: base URL from VITE_API_BASE_URL (default http://localhost:8000),
// every request sends `Authorization: Bearer <VITE_STAFF_TOKEN>`.
// Error body: {"code": "...", "message": "..."} — surfaced to the UI, never thrown raw.
// Demo tokens (one per role, see backend/app/rbac.py): demo-admin,
// demo-recruiter, demo-station-manager, demo-operator, demo-auditor.

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')
const TOKEN = import.meta.env.VITE_STAFF_TOKEN || 'demo-admin'

export const API_BASE_URL = BASE_URL
export const STAFF_TOKEN = TOKEN

async function request(path, { method = 'GET', body, params } = {}) {
  let url = `${BASE_URL}${path}`
  if (params) {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') q.set(k, v)
    }
    const s = q.toString()
    if (s) url += `?${s}`
  }
  let res
  try {
    res = await fetch(url, {
      method,
      headers: {
        Authorization: `Bearer ${TOKEN}`,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      ...(body ? { body: JSON.stringify(body) } : {}),
    })
  } catch (e) {
    throw new Error(`请求失败：无法连接后端 ${BASE_URL}（${e.message}）`)
  }
  let data = null
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    const err = new Error((data && data.message) || `请求失败（HTTP ${res.status}）`)
    err.code = data && data.code
    err.status = res.status
    throw err
  }
  return data
}

export const api = {
  summary: () => request('/api/v1/dashboard/summary'),
  vaultStats: () => request('/api/v1/vault/stats'),
  vaultKeys: () => request('/api/v1/vault/keys'),
  rotateKey: () => request('/api/v1/vault/rotate', { method: 'POST', body: {} }),
  audit: (params) => request('/api/v1/audit', { params }),
  auditVerify: () => request('/api/v1/audit/verify'),
  auditAlerts: () => request('/api/v1/audit/alerts'),
  retentionConfig: () => request('/api/v1/retention/config'),
  deletions: () => request('/api/v1/retention/deletions'),
  runRetention: () => request('/api/v1/retention/run', { method: 'POST', body: {} }),
  candidates: (params) => request('/api/v1/candidates', { params }),
  redact: (text) => request('/api/v1/redact', { method: 'POST', body: { text } }),
  detokenize: (token, reason) =>
    request('/api/v1/vault/detokenize', { method: 'POST', body: { token, reason } }),
}
