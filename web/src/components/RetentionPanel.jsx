import { Button, Card, Descriptions, Table, message } from 'antd'

const deletionColumns = [
  { title: '候选人', dataIndex: 'candidate_id', key: 'candidate_id', ellipsis: true },
  { title: '原因', dataIndex: 'reason', key: 'reason', width: 160 },
  { title: '动作', dataIndex: 'action', key: 'action', width: 110 },
  {
    title: '字段',
    dataIndex: 'fields',
    key: 'fields',
    render: (fields) => (fields || []).join('、'),
  },
  { title: '时间', dataIndex: 'created_at', key: 'created_at', width: 170 },
]

const REASON_LABEL = {
  retention_expired: '保留期到期',
  consent_withdrawn: '撤回同意',
  minor_24h: '未成年 24 小时',
  rights_request: '权利请求',
}

export default function RetentionPanel({ config, deletions, summary, onRun }) {
  const cfg = config?.config || summary?.retention_config || {}
  return (
    <Card title="保留与删除" style={{ marginBottom: 16 }}>
      <Descriptions size="small" column={3} bordered style={{ marginBottom: 16 }}>
        <Descriptions.Item label="未录用候选人">
          {cfg.rejected_days ?? '—'} 天
        </Descriptions.Item>
        <Descriptions.Item label="对话原文">
          {cfg.transcript_days ?? '—'} 天
        </Descriptions.Item>
        <Descriptions.Item label="未成年人信息">
          {cfg.minor_hours ?? '—'} 小时
        </Descriptions.Item>
        <Descriptions.Item label="待处理权利请求">
          {summary?.rights_pending ?? '—'}
        </Descriptions.Item>
        <Descriptions.Item label="已逾期权利请求">
          {summary?.rights_overdue ?? '—'}
        </Descriptions.Item>
        <Descriptions.Item label="审计日志保留">≥ 6 个月</Descriptions.Item>
      </Descriptions>
      <Button
        type="primary"
        onClick={async () => {
          try {
            await onRun()
          } catch (e) {
            message.error(e.message || '清理失败')
          }
        }}
      >
        立即执行一次保留清理
      </Button>
      <span style={{ marginLeft: 12, color: 'rgba(0,0,0,0.45)' }}>
        到期数据删除或匿名化，每次删除都留一条删除记录（下表）。
      </span>
      <Table
        size="small"
        style={{ marginTop: 16 }}
        rowKey="id"
        columns={deletionColumns.map((c) =>
          c.key === 'reason'
            ? { ...c, render: (v) => REASON_LABEL[v] || v }
            : c,
        )}
        dataSource={deletions?.records || []}
        pagination={{ pageSize: 10, showSizeChanger: false }}
      />
    </Card>
  )
}
