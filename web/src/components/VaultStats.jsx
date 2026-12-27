import { Alert, Button, Card, Descriptions, Statistic, Table, Tag, message } from 'antd'

export default function VaultStats({ summary, keys, onRotate }) {
  if (!summary) return null
  const v = summary.vault
  return (
    <Card title="个人信息保险箱" style={{ marginBottom: 16 }}>
      <div style={{ display: 'flex', gap: 24, flexWrap: 'wrap', marginBottom: 16 }}>
        <Statistic title="Token 总数" value={v.total_tokens} />
        <Statistic title="姓名 Token" value={v.by_type.name || 0} />
        <Statistic title="手机号 Token" value={v.by_type.phone || 0} />
        <Statistic title="当前密钥版本" value={`v${v.current_key_version}`} />
        <Statistic title="密钥版本数" value={v.key_versions.length} />
      </div>
      <Descriptions size="small" column={2} bordered>
        <Descriptions.Item label="密钥版本列表">
          {v.key_versions.map((n) => (
            <Tag key={n} color={n === v.current_key_version ? 'green' : 'default'}>
              v{n}
              {n === v.current_key_version ? '（当前）' : ''}
            </Tag>
          ))}
        </Descriptions.Item>
        <Descriptions.Item label="加密算法">AES-256-GCM（字段级），KMS 适配层管理密钥</Descriptions.Item>
        <Descriptions.Item label="候选人总数">{summary.candidates_total}</Descriptions.Item>
        <Descriptions.Item label="已匿名化">{summary.candidates_anonymized}</Descriptions.Item>
        <Descriptions.Item label="审计日志总数">{summary.audit_total}</Descriptions.Item>
        <Descriptions.Item label="近 24 小时审计">{summary.audit_last_24h}</Descriptions.Item>
      </Descriptions>
      <div style={{ marginTop: 16 }}>
        <Button
          type="primary"
          onClick={async () => {
            try {
              const res = await onRotate()
              message.success(`密钥已轮换到 v${res.new_version}，旧版本仍可解密`)
            } catch (e) {
              message.error(e.message || '轮换失败')
            }
          }}
        >
          轮换密钥
        </Button>
        <span style={{ marginLeft: 12, color: 'rgba(0,0,0,0.45)' }}>
          轮换后旧版本密钥保留，历史 Token 仍可解密；操作写入审计日志。
        </span>
      </div>
      {keys && keys.versions && (
        <Alert
          style={{ marginTop: 12 }}
          type="info"
          showIcon
          message={`KMS 密钥版本：${keys.versions.join(', ')}，当前 v${keys.current_version}`}
        />
      )}
    </Card>
  )
}
