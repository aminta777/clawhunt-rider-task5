import { useState } from 'react'
import { Button, Card, Input, Tag, message } from 'antd'
import { api } from '../api'

const { TextArea } = Input

const SAMPLE =
  '我叫王小明，电话13812345678，身份证610113200208155202，住在四川省成都市武侯区浆洗街123号，工资卡6230583287921740。'

export default function RedactDemo() {
  const [text, setText] = useState(SAMPLE)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  const run = async () => {
    setBusy(true)
    try {
      const res = await api.redact(text)
      setResult(res)
    } catch (e) {
      message.error(e.message || '脱敏失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="脱敏工具演示（进模型前先脱敏）" style={{ marginBottom: 16 }}>
      <TextArea
        rows={3}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="输入含姓名/手机号/身份证号/银行卡号/地址的文本"
      />
      <div style={{ marginTop: 12 }}>
        <Button type="primary" loading={busy} onClick={run}>
          脱敏
        </Button>
        <span style={{ marginLeft: 12, color: 'rgba(0,0,0,0.45)' }}>
          占位符形如〔手机号_1〕，映射表只在受控环境回填；示例为合成数据。
        </span>
      </div>
      {result && (
        <div style={{ marginTop: 16 }}>
          <div
            style={{
              background: '#f5f5f5',
              padding: 12,
              borderRadius: 6,
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-all',
            }}
          >
            {result.redacted_text}
          </div>
          <div style={{ marginTop: 8 }}>
            {result.mapping.map((m) => (
              <Tag key={m.placeholder} style={{ marginBottom: 4 }}>
                {m.placeholder}（{m.type_label}）：{m.value}
              </Tag>
            ))}
            {result.mapping.length === 0 && '未识别到个人信息'}
          </div>
        </div>
      )}
    </Card>
  )
}
