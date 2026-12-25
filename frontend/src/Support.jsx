import { useState } from 'react'
import {
  Headset,
  Search,
  ArrowRight,
  Inbox,
  ChevronRight,
  PackageSearch,
  Send as SendIcon,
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
  Clipboard,
  Empty,
  dateTime,
} from './shared'

function Compose({ ctx }) {
  const { api, go, notify, refresh, params } = ctx
  const [order, setOrder] = useState(params.get('order') || '')
  const [question, setQuestion] = useState('')
  const [busy, act] = useAct(notify)
  const [key, setKey] = useState(crypto.randomUUID())
  function submit(e) {
    e.preventDefault()
    act(async () => {
      const row = await api('questions', { question, order_id: order.trim().toUpperCase() || null }, key)
      setKey(crypto.randomUUID())
      setQuestion('')
      await refresh()
      go('/support?id=' + row.ticket_id)
      notify(row.status === 'draft' ? '答复草稿已生成' : '已进入人工队列')
    })
  }
  return (
    <Panel title="登记咨询" sub="商品依据来自当前 SKU。物流和售后请填写订单号。">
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
  const [links, linkError] = useLoad(() => api('links/' + t.ticket_id), [api, t.ticket_id, ctx.revision])
  const [reply, set] = useState(t.suggested_de || '')
  function finish(e) {
    e.preventDefault()
    act(async () => {
      await api('questions/' + t.ticket_id + '/resolve', { answer_de: reply })
      await refresh()
      notify(external ? '已更新顾客回执页' : '已登记人工答复')
    })
  }
  return (
    <Panel
      title={t.ticket_id}
      action={<Status value={t.status} />}
      sub={
        dateTime(t.created_at) + ' · ' + (external ? '商品页来信' : t.order_id ? '订单咨询' : '商品咨询')
      }
    >
      <div className="inquiry">{t.question}</div>
      {t.plan_id && (
        <Button variant="outline" onClick={() => go('/ads?plan=' + t.plan_id)}>
          来源 {t.plan_id}
          <ArrowRight />
        </Button>
      )}
      {linkError && <p className="error">{linkError}</p>}
      {links?.orders.map((o) => (
        <button key={o.order_id} className="row ref" onClick={() => go('/orders?id=' + o.order_id)}>
          关联订单 {o.order_id}
          <Status value={o.status} />
        </button>
      ))}
      {links?.returns.map((r) => (
        <button key={r.return_id} className="row ref" onClick={() => go('/returns?id=' + r.return_id)}>
          关联售后 {r.return_id}
          <Status value={r.status} />
        </button>
      ))}
      {canEdit && links && external && !links.orders.length && (
        <Button
          variant="outline"
          onClick={() => go('/orders?create=1&ticket=' + t.ticket_id + '&plan=' + t.plan_id)}
        >
          关联已付款订单
          <ArrowRight />
        </Button>
      )}
      <div className="factbox">
        <h3>核实依据</h3>
        <p className="pre">{t.explanation}</p>
        {t.retrieval !== 'order' && t.source_notes?.map((s, i) => <p key={i}>· {s}</p>)}
        <div className="actions">
          {(t.fact_ids || []).map((x) => (
            <code key={x}>{x}</code>
          ))}
        </div>
      </div>
      {t.order_id && (
        <div className="actions">
          <Button variant="outline" onClick={() => go('/orders?id=' + t.order_id)}>
            查看 {t.order_id}
          </Button>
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
  const [type, filter] = useState(''),
    [query, search] = useState('')
  const rows = state.tickets.filter(
    (t) =>
      (!type || t.status === type || t.retrieval === type) &&
      [t.ticket_id, t.question, t.order_id, t.plan_id]
        .join(' ')
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  )
  const ticket = rows.find((t) => t.ticket_id === (params.get('id') || params.get('record'))) || rows[0]
  return (
    <div className="work-grid">
      <div className="stack">
        {ctx.canEdit && <Compose ctx={ctx} />}
        <Panel
          title="咨询收件箱"
          sub={rows.length + ' 条'}
          action={
            <Select aria-label="筛选咨询" value={type} onChange={(e) => filter(e.target.value)}>
              <option value="">全部</option>
              <option value="landing">商品页来信</option>
              <option value="order">订单咨询</option>
              <option value="needs_human_review">待人工</option>
              <option value="draft">草稿</option>
              <option value="resolved">已处理</option>
            </Select>
          }
        >
          <Input
            type="search"
            placeholder="搜索问题、订单或工单号"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <div className="list">
            {!rows.length ? (
              <Empty title="没有匹配的咨询" />
            ) : (
              rows.map((t) => (
                <button
                  className={'list-row ' + (ticket === t ? 'picked' : '')}
                  key={t.ticket_id}
                  onClick={() => go('/support?id=' + t.ticket_id)}
                >
                  <span>
                    <b>{t.question}</b>
                    <small>
                      {t.retrieval === 'landing' ? '商品页 · ' : ''}
                      {t.order_id || t.ticket_id} · {dateTime(t.created_at)}
                    </small>
                  </span>
                  <Status value={t.status} />
                  <ChevronRight size={14} />
                </button>
              ))
            )}
          </div>
        </Panel>
      </div>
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
  )
}
