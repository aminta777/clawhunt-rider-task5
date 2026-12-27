import { useCallback, useEffect, useState } from 'react'
import { Alert, Layout, Spin, Typography, message } from 'antd'
import VaultStats from './components/VaultStats'
import AuditTable from './components/AuditTable'
import RetentionPanel from './components/RetentionPanel'
import RedactDemo from './components/RedactDemo'
import CandidateTable from './components/CandidateTable'
import { api, API_BASE_URL, STAFF_TOKEN } from './api'

const { Header, Content } = Layout
const { Title, Text } = Typography

export default function App() {
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [summary, setSummary] = useState(null)
  const [keys, setKeys] = useState(null)
  const [audit, setAudit] = useState(null)
  const [verify, setVerify] = useState(null)
  const [alerts, setAlerts] = useState(null)
  const [retentionConfig, setRetentionConfig] = useState(null)
  const [deletions, setDeletions] = useState(null)
  const [candidates, setCandidates] = useState(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [sum, k, au, ve, al, rc, dl, cd] = await Promise.all([
        api.summary(),
        api.vaultKeys(),
        api.audit({ limit: 50 }),
        api.auditVerify(),
        api.auditAlerts(),
        api.retentionConfig(),
        api.deletions(),
        api.candidates({}),
      ])
      setSummary(sum)
      setKeys(k)
      setAudit(au)
      setVerify(ve)
      setAlerts(al)
      setRetentionConfig(rc)
      setDeletions(dl)
      setCandidates(cd)
    } catch (e) {
      setError(e.message || '加载失败')
      message.error(e.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const handleRotate = useCallback(async () => {
    const res = await api.rotateKey()
    await load()
    return res
  }, [load])

  const handleRunRetention = useCallback(async () => {
    const res = await api.runRetention()
    message.success(
      `保留清理完成：未录用 ${res.rejected} 人、对话 ${res.transcript} 条、未成年 ${res.minor} 人`,
    )
    await load()
    return res
  }, [load])

  return (
    <Layout style={{ minHeight: '100vh', background: '#f5f5f5' }}>
      <Header style={{ background: '#001529', padding: '0 24px', height: 'auto', lineHeight: 'normal' }}>
        <div style={{ padding: '16px 0' }}>
          <Title level={3} style={{ color: '#fff', margin: 0 }}>
            数据安全与合规（任务 5/5 MVP）
          </Title>
          <Text style={{ color: 'rgba(255,255,255,0.65)' }}>
            个人信息保险箱 · 脱敏 · 权限 · 审计 · 保留与删除 · 数据为按合同生成的模拟数据
            （synthetic），不含任何真实个人信息 · 后端：{API_BASE_URL} · 当前演示身份：{STAFF_TOKEN}
          </Text>
        </div>
      </Header>
      <Content style={{ padding: 24, maxWidth: 1200, margin: '0 auto', width: '100%' }}>
        {error && (
          <Alert
            type="error"
            showIcon
            message="数据加载失败"
            description={error}
            style={{ marginBottom: 16 }}
          />
        )}
        <Spin spinning={loading} tip="加载中…" size="large">
          <VaultStats summary={summary} keys={keys} onRotate={handleRotate} />
          <AuditTable audit={audit} verify={verify} alerts={alerts} />
          <RetentionPanel
            config={retentionConfig}
            deletions={deletions}
            summary={summary}
            onRun={handleRunRetention}
          />
          <RedactDemo />
          <CandidateTable data={candidates} onReload={load} />
        </Spin>
      </Content>
    </Layout>
  )
}
