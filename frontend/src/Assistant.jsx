import { useState, useEffect, useRef } from 'react'
import {
  Sparkles,
  ArrowUp,
  Plus,
  ArrowUpRight,
  History,
  ChartColumnIncreasing,
  Search,
  Feather,
  Headset,
  LoaderCircle,
} from 'lucide-react'
import { Button, Card, Status, Textarea, Modal, Empty, dateTime, useLoad, useAct, Read } from './shared'

const modules = { analytics: '经营复盘', support: '客户服务', content: '内容创作', ads: '推广活动' }
const prompts = [
  [Feather, '准备推广素材', '写一版德语商品文案，用新稿提交 18 欧元的广告方案。'],
  [Search, '查询物流', '查订单 DE-1006 的物流'],
  [Headset, '核实顾客问题', '帮我回复顾客：这款杯子能保温多久？'],
  [ChartColumnIncreasing, '复盘近期经营', '最近7天的销售额和退款是多少？'],
]

export default function Assistant({ ctx }) {
  const { api, sku, revision, refresh, canEdit, notify, go, params } = ctx
  const id = params.get('id')
  const [history, show] = useState(false)
  const [input, set] = useState(''),
    [busy, act] = useAct(notify)
  const [config, error, retryConfig] = useLoad(() => api('chat'), [api, revision])
  const [thread, te, retryThread] = useLoad(
    () => (id ? api('chat/' + encodeURIComponent(id)) : Promise.resolve({ turns: [] })),
    [id, api, revision],
  )
  const last = useRef({}),
    field = useRef(),
    bottom = useRef()

  useEffect(() => {
    if (thread?.turns.length) bottom.current?.scrollIntoView({ behavior: 'instant', block: 'end' })
  }, [thread])

  async function submit(e) {
    e.preventDefault()
    const message = input.trim()
    if (!message || busy || !canEdit) return
    const fp = JSON.stringify([message, id])
    if (fp !== last.current.fp) last.current = { fp, key: crypto.randomUUID() }
    await act(async () => {
      const result = await api('chat', { message, conversation_id: id }, last.current.key)
      last.current = {}
      set('')
      go('/chat?id=' + result.conversation_id, { keepScroll: true })
      await refresh()
      field.current?.focus()
    })
  }

  function jump(r) {
    if (r.order_id) return go('/orders?id=' + r.order_id)
    if (r.agent === 'analytics' && !r.actual) return go('/analytics?weekly=1')
    go(
      '/' +
        r.agent +
        (r.ref ? '?' + (r.agent === 'ads' ? 'plan' : 'id') + '=' + encodeURIComponent(r.ref) : ''),
    )
  }

  return (
    <div className="assistant">
      <div className="row">
        <div>
          <h1>运营助手</h1>
          <p className="muted">
            <span className="mono">{sku}</span> · {config?.router_model ? '模型分类' : '本地规则识别'} ·{' '}
            {canEdit ? '团队会话' : '只读查阅'}
          </p>
        </div>
        <div className="actions">
          <Button variant="outline" onClick={() => show(true)}>
            <History />
            历史记录
          </Button>
          {canEdit && (
            <Button
              variant="outline"
              onClick={() => {
                set('')
                go('/chat')
              }}
              disabled={busy}
            >
              <Plus />
              新对话
            </Button>
          )}
        </div>
      </div>

      {!canEdit && (
        <p className="hint">当前为审核员只读权限，可从右上角「历史记录」查看团队已执行的对话与结果。</p>
      )}

      {!config || !thread ? (
        <Read
          error={te || error}
          onRetry={() => {
            retryConfig()
            retryThread()
          }}
          rows={4}
        />
      ) : (
        <>
          <div className="turns" aria-live="polite">
            {!thread.turns.length ? (
              <div className="starters">
                <span className="spark" aria-hidden="true">
                  <Sparkles size={28} />
                </span>
                <h2>今天要处理什么？</h2>
                <p>可以从一条问题开始，也可以把制稿、送审和经营复盘放在同一条任务里。</p>
                <div className="equal-grid">
                  {prompts.map(([Icon, title, q]) => (
                    <button
                      type="button"
                      key={title}
                      disabled={!canEdit}
                      onClick={() => {
                        set(q)
                        field.current?.focus()
                      }}
                    >
                      <b>
                        <Icon size={17} aria-hidden="true" />
                        {title}
                      </b>
                      <small>{q}</small>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              thread.turns.map((t) => (
                <div className="turn" key={t.id}>
                  <p className="query">{t.message}</p>
                  <div className="assistant-name">
                    <Sparkles size={17} aria-hidden="true" />
                    运营助手 <small>{dateTime(t.created_at)}</small>
                  </div>
                  <p>{t.summary}</p>
                  {t.results.map((r, i) => (
                    <Card className="answer" key={i}>
                      <div className="row">
                        <strong>{modules[r.agent] || r.agent}</strong>
                        <Status value={r.status} />
                      </div>
                      <p className="pre">{r.text}</p>
                      <div className="actions">
                        {r.ref && <code>{r.ref}</code>}
                        <Button size="sm" variant="link" onClick={() => jump(r)}>
                          {r.order_id ? '查看订单' : '查看' + (modules[r.agent] || '详情')}{' '}
                          <ArrowUpRight />
                        </Button>
                      </div>
                    </Card>
                  ))}
                </div>
              ))
            )}
            {busy && (
              <p className="loading" role="status">
                <LoaderCircle className="animate-spin" size={16} />
                正在读取商品和业务记录…
              </p>
            )}
            <div ref={bottom} />
          </div>
          {canEdit && (
            <form className="composer" onSubmit={submit}>
              <Textarea
                name="message"
                aria-label="运营任务"
                maxLength={600}
                rows={2}
                ref={field}
                value={input}
                placeholder="输入任务或订单号，Enter 发送，Shift + Enter 换行"
                onChange={(e) => set(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    e.currentTarget.form.requestSubmit()
                  }
                }}
              />
              <div className="row">
                <small>
                  {config.embedding || config.model || config.router_model
                    ? '已启用外部模型，请不要输入敏感信息。'
                    : '审批、公开发布和退款仍需人工确认。'}
                </small>
                <Button type="submit" disabled={busy || !input.trim()}>
                  发送 <ArrowUp />
                </Button>
              </div>
            </form>
          )}
        </>
      )}

      {history && (
        <Modal
          title="团队历史对话"
          sub={sku + ' · ' + (config?.threads.length || 0) + ' 段'}
          close={() => show(false)}
        >
          {config?.threads.length ? (
            <div className="list">
              {config.threads.map((r) => (
                <button
                  type="button"
                  className={'list-row ' + (r.id === id ? 'picked' : '')}
                  aria-current={r.id === id ? 'true' : undefined}
                  key={r.id}
                  onClick={() => {
                    show(false)
                    go('/chat?id=' + r.id)
                    set('')
                  }}
                >
                  <span>
                    <b>{r.title}</b>
                    <small>
                      {dateTime(r.updated_at)} · {r.count} 轮
                    </small>
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <Empty title="暂无对话" />
          )}
        </Modal>
      )}
    </div>
  )
}
