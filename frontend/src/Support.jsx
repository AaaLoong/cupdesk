import { useEffect, useRef, useState } from 'react'
import {
  Headset,
  Search,
  ArrowRight,
  ChevronRight,
  PackageSearch,
  Send as SendIcon,
  Plus,
  X,
} from 'lucide-react'
import {
  Panel,
  Field,
  Input,
  Textarea,
  Button,
  Send,
  Select,
  Status,
  useAct,
  useLoad,
  Read,
  Clipboard,
  Empty,
  dateTime,
} from './shared'

function Compose({ ctx, onClose }) {
  const { api, go, notify, refresh, params } = ctx
  const [order, setOrder] = useState(params.get('order') || '')
  const [question, setQuestion] = useState('')
  const [busy, act] = useAct(notify)
  const [key, setKey] = useState(crypto.randomUUID())

  useEffect(() => {
    const orderParam = params.get('order')
    if (orderParam) setOrder(orderParam)
  }, [params.get('order')])

  function submit(e) {
    e.preventDefault()
    act(async () => {
      const row = await api(
        'questions',
        { question, order_id: order.trim().toUpperCase() || null },
        key,
      )
      setKey(crypto.randomUUID())
      setQuestion('')
      await refresh()
      onClose?.()
      go('/support?id=' + row.ticket_id, { keepScroll: true })
      notify(row.status === 'draft' ? '答复草稿已生成' : '已进入人工队列')
    })
  }

  return (
    <Panel
      title="登记咨询"
      sub="商品依据来自当前 SKU。物流和售后请填写订单号。"
      action={
        onClose && (
          <Button type="button" variant="ghost" size="icon" aria-label="收起登记表单" onClick={onClose}>
            <X size={16} />
          </Button>
        )
      }
    >
      <form className="form" onSubmit={submit}>
        <Field title="订单号（选填）">
          <Input
            name="order_id"
            value={order}
            placeholder="如 DE-1006"
            maxLength={64}
            onChange={(e) => {
              setOrder(e.target.value)
              setKey(crypto.randomUUID())
            }}
          />
        </Field>
        <Field title="顾客问题">
          <Textarea
            name="question"
            required
            minLength={2}
            maxLength={600}
            value={question}
            onChange={(e) => {
              setQuestion(e.target.value)
              setKey(crypto.randomUUID())
            }}
            placeholder={order ? '例如：订单发到哪了？能换货吗？' : '例如：杯盖能放进洗碗机吗？'}
          />
        </Field>
        <Send busy={busy}>
          <PackageSearch />
          查询并拟答
        </Send>
      </form>
    </Panel>
  )
}

function Ticket({ ticket: t, ctx }) {
  const { api, go, canEdit, refresh, notify } = ctx
  const [busy, act] = useAct(notify)
  const external = t.retrieval === 'landing'
  const [links, linkError, retryLinks] = useLoad(
    () => api('links/' + t.ticket_id),
    [api, t.ticket_id, ctx.revision],
  )
  const [reply, set] = useState(t.suggested_de || '')

  function finish(e) {
    e.preventDefault()
    act(async () => {
      await api('questions/' + t.ticket_id + '/resolve', { answer_de: reply })
      await refresh()
      notify(external ? '已更新顾客回执页' : '已登记人工答复')
    })
  }

  const linkedOrderIds = new Set((links?.orders || []).map((o) => o.order_id))

  return (
    <Panel
      title={t.ticket_id}
      action={<Status value={t.status} />}
      sub={
        dateTime(t.created_at) + ' · ' + (external ? '商品页来信' : t.order_id ? '订单咨询' : '商品咨询')
      }
    >
      <div className="inquiry">{t.question}</div>

      <div className="actions">
        {t.plan_id && (
          <Button variant="outline" size="sm" onClick={() => go('/ads?plan=' + t.plan_id)}>
            来源 {t.plan_id}
            <ArrowRight />
          </Button>
        )}
        {links?.orders.map((o) => (
          <Button
            key={o.order_id}
            variant="outline"
            size="sm"
            onClick={() => go('/orders?id=' + o.order_id)}
          >
            关联订单 {o.order_id}
            <Status value={o.status} />
          </Button>
        ))}
        {links?.returns.map((r) => (
          <Button
            key={r.return_id}
            variant="outline"
            size="sm"
            onClick={() => go('/returns?id=' + r.return_id)}
          >
            关联售后 {r.return_id}
            <Status value={r.status} context="return" />
          </Button>
        ))}
        {canEdit && links && external && !links.orders.length && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => go('/orders?create=1&ticket=' + t.ticket_id + '&plan=' + t.plan_id)}
          >
            关联已付款订单
            <ArrowRight />
          </Button>
        )}
      </div>

      {linkError && <Read error={linkError} onRetry={retryLinks} />}

      <div className="factbox">
        <h3>核实依据</h3>
        <p className="pre">{t.explanation}</p>
        {t.retrieval !== 'order' && t.source_notes?.map((s, i) => <p key={i}>· {s}</p>)}
        {!!t.fact_ids?.length && (
          <div className="actions">
            {t.fact_ids.map((x) => (
              <code key={x}>{x}</code>
            ))}
          </div>
        )}
      </div>

      {t.order_id && (
        <div className="actions">
          {!linkedOrderIds.has(t.order_id) && (
            <Button variant="outline" onClick={() => go('/orders?id=' + t.order_id)}>
              查看 {t.order_id}
            </Button>
          )}
          {canEdit && (
            <Button onClick={() => go('/returns?order=' + t.order_id + '&ticket=' + t.ticket_id)}>
              发起售后
              <ArrowRight />
            </Button>
          )}
        </div>
      )}

      {t.answer_de && (
        <div className="form">
          <div className="row">
            <h3>{external ? '已发送到回执页' : '德语答复'}</h3>
            <Clipboard value={t.answer_de} notify={notify} />
          </div>
          <blockquote className="pre" lang="de">
            {t.answer_de}
          </blockquote>
        </div>
      )}

      {t.status === 'needs_human_review' && canEdit && (
        <form className="form" onSubmit={finish}>
          <Field title={t.suggested_de ? '复核建议内容并答复' : '人工核实后的德语答复'}>
            <Textarea
              required
              minLength={2}
              maxLength={1500}
              name="answer_de"
              rows={4}
              lang="de"
              value={reply}
              onChange={(e) => set(e.target.value)}
            />
          </Field>
          <p className="explain">
            {external
              ? '提交后，持有原咨询回执的顾客即可看到答复。不要填写内部信息。'
              : '仅登记处理结果，不会自动发送给顾客。'}
          </p>
          <Send busy={busy}>
            <SendIcon />
            {external ? '确认回复顾客' : '登记答复'}
          </Send>
        </form>
      )}
    </Panel>
  )
}

export default function ServiceDesk({ ctx }) {
  const { params, go, state } = ctx
  const orderParam = params.get('order')
  const [statusFilter, setStatusFilter] = useState(params.get('filter') || '')
  const [sourceFilter, setSourceFilter] = useState('')
  const [query, search] = useState('')
  const [showCompose, setShowCompose] = useState(() => Boolean(orderParam) || !state.tickets.length)
  const detailRef = useRef(null)

  useEffect(() => {
    if (orderParam) setShowCompose(true)
  }, [orderParam])

  useEffect(() => {
    const f = params.get('filter') || ''
    if (f) setStatusFilter(f)
  }, [params.get('filter')])

  const rows = state.tickets.filter((t) => {
    const statusOk = !statusFilter || t.status === statusFilter
    const sourceOk =
      !sourceFilter ||
      (sourceFilter === 'landing' && t.retrieval === 'landing') ||
      (sourceFilter === 'order' && Boolean(t.order_id)) ||
      (sourceFilter === 'product' && t.retrieval !== 'landing' && !t.order_id)
    const q = query.trim().toLowerCase()
    const queryOk =
      !q || [t.ticket_id, t.question, t.order_id, t.plan_id].join(' ').toLowerCase().includes(q)
    return statusOk && sourceOk && queryOk
  })
  const ticket =
    rows.find((t) => t.ticket_id === (params.get('id') || params.get('record'))) || rows[0]

  const pendingHuman = state.tickets.filter((t) => t.status === 'needs_human_review').length
  const landingCount = state.tickets.filter((t) => t.retrieval === 'landing').length

  function selectTicket(ticketId) {
    go('/support?id=' + ticketId, { keepScroll: true })
    if (window.innerWidth <= 860) {
      requestAnimationFrame(() =>
        detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }),
      )
    }
  }

  return (
    <div className="stack">
      <div className="work-grid">
        <div className="stack">
          {ctx.canEdit && showCompose && (
            <Compose
              ctx={ctx}
              onClose={state.tickets.length ? () => setShowCompose(false) : undefined}
            />
          )}
          <Panel
            title="咨询收件箱"
            sub={
              rows.length +
              ' 条 · 待人工 ' +
              pendingHuman +
              ' 条 · 商品页来信 ' +
              landingCount +
              ' 条'
            }
            action={
              ctx.canEdit && !showCompose ? (
                <Button size="sm" onClick={() => setShowCompose(true)}>
                  <Plus />
                  登记咨询
                </Button>
              ) : null
            }
          >
            <div className="search-box">
              <Search size={15} aria-hidden="true" />
              <Input
                type="search"
                aria-label="搜索咨询"
                placeholder="搜索问题、订单号或工单号"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </div>
            <div className="cols">
              <Select
                aria-label="按状态筛选咨询"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="">全部状态</option>
                <option value="needs_human_review">待人工</option>
                <option value="draft">答复草稿</option>
                <option value="resolved">已处理</option>
              </Select>
              <Select
                aria-label="按来源筛选咨询"
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
              >
                <option value="">全部来源</option>
                <option value="landing">商品页来信</option>
                <option value="order">订单咨询</option>
                <option value="product">商品咨询</option>
              </Select>
            </div>
            <div className="list">
              {!rows.length ? (
                <Empty
                  title="没有匹配的咨询"
                  action={
                    (statusFilter || sourceFilter || query) && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setStatusFilter('')
                          setSourceFilter('')
                          search('')
                        }}
                      >
                        重置筛选
                      </Button>
                    )
                  }
                />
              ) : (
                rows.map((t) => {
                  const activeRow = ticket === t
                  return (
                    <button
                      type="button"
                      aria-current={activeRow ? 'true' : undefined}
                      className={'list-row list-clamp ' + (activeRow ? 'picked' : '')}
                      key={t.ticket_id}
                      onClick={() => selectTicket(t.ticket_id)}
                    >
                      <span>
                        <b>{t.question}</b>
                        <small>
                          {t.retrieval === 'landing' ? '商品页 · ' : ''}
                          <span className="mono">{t.order_id || t.ticket_id}</span> ·{' '}
                          {dateTime(t.created_at)}
                        </small>
                      </span>
                      <Status value={t.status} />
                      <ChevronRight size={14} aria-hidden="true" />
                    </button>
                  )
                })
              )}
            </div>
          </Panel>
        </div>
        <div ref={detailRef}>
          {ticket ? (
            <Ticket ctx={ctx} ticket={ticket} key={ticket.ticket_id} />
          ) : (
            <Panel title="工单详情">
              <Empty
                icon={Headset}
                title="等待顾客咨询"
                sub="推广页收到的问题会自动进入左侧收件箱，也可主动登记。"
              />
            </Panel>
          )}
        </div>
      </div>
    </div>
  )
}
