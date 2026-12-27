import { useState } from 'react'
import { Button, Card, Input, Modal, Table, Tag, message } from 'antd'
import { api } from '../api'

const columns = [
  { title: '候选人', dataIndex: 'id', key: 'id', ellipsis: true, width: 220 },
  { title: '姓名（掩码）', dataIndex: 'name_masked', key: 'name_masked', width: 110 },
  { title: '手机（掩码）', dataIndex: 'phone_masked', key: 'phone_masked', width: 130 },
  { title: '城市', dataIndex: 'city', key: 'city', width: 80 },
  { title: '站点', dataIndex: 'station_id', key: 'station_id', width: 90 },
  { title: '状态', dataIndex: 'status', key: 'status', width: 110 },
  { title: '同意版本', dataIndex: 'consent_version', key: 'consent_version', width: 90 },
]

export default function CandidateTable({ data, onReload }) {
  const [detok, setDetok] = useState(null)
  const [reason, setReason] = useState('电话回访确认')
  const [busy, setBusy] = useState(false)

  const cols = [
    ...columns,
    {
      title: '操作',
      key: 'action',
      width: 110,
      render: (_, row) => (
        <Button
          size="small"
          disabled={!row.phone_token}
          onClick={() => setDetok({ row, field: 'phone', token: row.phone_token })}
        >
          解密手机
        </Button>
      ),
    },
  ]

  const doDetokenize = async () => {
    if (!detok) return
    if (!reason.trim()) {
      message.error('解密必须写理由')
      return
    }
    setBusy(true)
    try {
      const res = await api.detokenize(detok.token, reason.trim())
      Modal.success({
        title: '解密结果（已写审计）',
        content: `手机号：${res.value}（${res.masked}，密钥 v${res.key_version}）`,
      })
      setDetok(null)
      onReload()
    } catch (e) {
      message.error(e.message || '解密失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="候选人（仅掩码值，明文只存在保险箱）" style={{ marginBottom: 16 }}>
      <Table
        size="small"
        rowKey="id"
        columns={cols}
        dataSource={data?.candidates || []}
        pagination={{ pageSize: 10, showSizeChanger: false }}
      />
      <div style={{ color: 'rgba(0,0,0,0.45)' }}>
        列表只返回掩码（138****8000 / 王**）与 Token；解密需写理由并写入审计日志，
        审计员角色无解密权限。当前演示身份看到的是其数据范围内的候选人。
      </div>
      <Modal
        open={!!detok}
        title="解密手机号"
        onCancel={() => setDetok(null)}
        onOk={doDetokenize}
        confirmLoading={busy}
        okText="解密（写审计）"
      >
        <p>
          候选人：<Tag>{detok?.row.id}</Tag>
        </p>
        <p>Token：{detok?.token}</p>
        <Input
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="解密理由（必填，写入审计日志）"
        />
      </Modal>
    </Card>
  )
}
