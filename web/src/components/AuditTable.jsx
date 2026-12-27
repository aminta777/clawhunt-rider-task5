import { Alert, Card, Table, Tag } from 'antd'

const columns = [
  { title: 'Seq', dataIndex: 'seq', key: 'seq', width: 70 },
  { title: '操作人', dataIndex: 'actor', key: 'actor', width: 130 },
  { title: '角色', dataIndex: 'role', key: 'role', width: 110 },
  { title: '动作', dataIndex: 'action', key: 'action', width: 130 },
  { title: '资源', dataIndex: 'resource_type', key: 'resource_type', width: 130 },
  { title: '资源 ID', dataIndex: 'resource_id', key: 'resource_id', ellipsis: true },
  { title: '时间', dataIndex: 'created_at', key: 'created_at', width: 170 },
]

export default function AuditTable({ audit, verify, alerts }) {
  const flagged = (alerts?.alerts || []).filter((a) => a.flagged)
  return (
    <Card title="审计日志（只追加 · 哈希链）" style={{ marginBottom: 16 }}>
      {verify && (
        <Alert
          style={{ marginBottom: 12 }}
          type={verify.ok ? 'success' : 'error'}
          showIcon
          message={
            verify.ok
              ? `哈希链校验通过，共 ${verify.checked} 行`
              : `哈希链校验失败：首个被篡改行 seq=${verify.first_bad_seq}（${verify.reason}）`
          }
        />
      )}
      {flagged.length > 0 && (
        <Alert
          style={{ marginBottom: 12 }}
          type="warning"
          showIcon
          message={`异常告警：${flagged.map((a) => `${a.actor} 1 小时内 ${a.action} ${a.count_last_hour} 次`).join('；')}`}
        />
      )}
      {(!alerts || (alerts.alerts || []).length === 0) && (
        <Alert
          style={{ marginBottom: 12 }}
          type="info"
          showIcon
          message="近 1 小时内无异常查看/解密/导出行为（阈值 20 次/人）"
        />
      )}
      <Table
        size="small"
        rowKey="seq"
        columns={columns}
        dataSource={audit?.entries || []}
        pagination={{ pageSize: 10, showSizeChanger: false }}
        expandable={{
          expandedRowRender: (row) => (
            <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
              {JSON.stringify(row.detail || {}, null, 2)}
            </pre>
          ),
        }}
      />
      <div style={{ color: 'rgba(0,0,0,0.45)', marginTop: 8 }}>
        审计日志保留 ≥6 个月；篡改任意一行后校验会指出首个被篡改的 seq（见
        <Tag style={{ margin: '0 4px' }}>scripts/verify_audit.py</Tag>）。
      </div>
    </Card>
  )
}
