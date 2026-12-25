import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Clock3,
  Download,
  FileUp,
  History,
  Package,
  PackageCheck,
  Plus,
  RotateCcw,
  Search,
  Trash2,
  Truck,
} from 'lucide-react'
import {
  Button,
  Card,
  Empty,
  Field,
  Input,
  Modal,
  Read,
  Select,
  Status,
  Textarea,
  berlin,
  cents,
  euros,
  fullDateTime,
  money,
} from './shared'
import './Orders.css'

const states = {
  paid: '待发货',
  partial: '部分发货',
  shipped: '运输中',
  delivered: '已签收',
  cancelled: '已取消',
}
const phases = { pending: '待审核', approved: '待处理', rejected: '已驳回', completed: '已完成' }
const reasons = {
  damaged: '运输破损',
  wrong_item: '发错商品',
  quality: '质量问题',
  changed_mind: '顾客改变主意',
  other: '其他',
}
const actions = {
  paid: '登记支付',
  shipped: '发货',
  delivered: '签收',
  track: '更新轨迹',
  cancelled: '取消订单',
  requested: '发起申请',
  approved: '核准',
  rejected: '驳回',
  completed: '处理完成',
}
const code = {
  pattern: '[A-Za-z0-9][A-Za-z0-9_.\\-]{0,63}',
  maxLength: 64,
  title: '1 至 64 位，字母或数字开头，可含点、短横线和下划线',
}
const dateProps = () => ({ type: 'date', defaultValue: berlin(), max: berlin(), required: true })
const amountProps = {
  type: 'number',
  min: '0.01',
  step: '0.01',
  inputMode: 'decimal',
  required: true,
}
const PAGE_SIZE = 20

function Options({ values, ...props }) {
  return (
    <Select {...props}>
      {Object.entries(values).map(([value, text]) => (
        <option value={value} key={value}>
          {text}
        </option>
      ))}
    </Select>
  )
}

function Problem({ text }) {
  return text ? (
    <p role="alert" className="error">
      {text}
    </p>
  ) : null
}

// 请求参数变化时废弃旧结果，防止切换商品后把上一笔订单用于当前操作。
function useLoad(ctx, path) {
  const [state, setState] = useState({})
  const [retry, setRetry] = useState(0)
  const key = [ctx.sku, ctx.revision, path, retry].join('|')
  const api = useRef(ctx.api)
  api.current = ctx.api
  useEffect(() => {
    let active = true
    if (path)
      api
        .current(path)
        .then((data) => {
          if (active) setState({ key, data })
        })
        .catch((error) => {
          if (active) setState({ key, error: error.message })
        })
    return () => {
      active = false
    }
  }, [key, path])
  return { ...(state.key === key ? state : {}), retry: () => setRetry((r) => r + 1) }
}

// 同一表单在网络响应丢失后重试时沿用编号，修改表单后才换新编号。
function Submit({
  ctx,
  submit,
  build,
  done,
  close,
  children,
  disabled = false,
  danger = false,
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const attempt = useRef({})
  async function save(event) {
    event.preventDefault()
    if (attempt.current.busy) return
    setError('')
    setBusy(true)
    attempt.current.busy = true
    try {
      const [path, body] = build(Object.fromEntries(new FormData(event.currentTarget)))
      const signature = JSON.stringify([path, body])
      if (attempt.current.signature !== signature)
        attempt.current = { busy: true, signature, key: crypto.randomUUID() }
      const row = await ctx.api(path, body, attempt.current.key)
      if (row.valid === false) throw new Error(row.errors.join('；'))
      // 先完成当前工作区刷新，再路由到详情。迟到的 revision 不能卸载下一步已打开的审批弹窗。
      await ctx.refresh().catch(() => ctx.notify('记录已保存，刷新失败，请重新加载。', true))
      done(row)
    } catch (err) {
      setError(err.message)
    } finally {
      attempt.current.busy = false
      setBusy(false)
    }
  }
  return (
    <form className="od-stack" onSubmit={save}>
      <fieldset disabled={busy} className="od-stack">
        {children}
      </fieldset>
      <Problem text={error} />
      <div className="form-actions">
        {close && (
          <Button type="button" variant="outline" disabled={busy} onClick={close}>
            取消
          </Button>
        )}
        <Button type="submit" variant={danger ? 'destructive' : 'default'} disabled={disabled || busy}>
          {busy ? '正在提交…' : submit}
        </Button>
      </div>
    </form>
  )
}

function Register({ ctx, close }) {
  const { sku, products, go, notify } = ctx
  const campaigns = useLoad(ctx, 'campaigns')
  const nextLine = useRef(1)
  const makeLine = (id, item) => ({
    id,
    sku: item,
    quantity: 1,
    unit: euros(products.find((p) => p.sku === item)?.price_cents),
    plan_id: id === 0 ? ctx.params.get('plan') || '' : '',
  })
  const [lines, setLines] = useState(() => [makeLine(0, sku)])
  const [status, setStatus] = useState('paid')
  const change = (id, values) =>
    setLines((all) => all.map((line) => (line.id === id ? { ...line, ...values } : line)))
  const lineSubtotal = (line) => {
    const qty = Number(line.quantity)
    const unit = cents(line.unit)
    return Number.isFinite(qty) && qty > 0 ? unit * qty : 0
  }
  const total = lines.reduce((sum, line) => sum + lineSubtotal(line), 0)
  function build(fields) {
    const items = lines.map((line) => ({
      sku: line.sku,
      quantity: Number(line.quantity),
      unit_cents: cents(line.unit),
      plan_id: line.plan_id.trim() || null,
    }))
    return [
      'orders',
      { ...fields, status, lines: items, source_ticket_id: ctx.params.get('ticket') || null },
    ]
  }
  return (
    <Modal
      wide
      lockOutside
      title="录入订单"
      sub="登记已支付订单，日期按柏林时间填写，金额使用欧元。"
      close={close}
    >
      <Submit
        ctx={ctx}
        build={build}
        submit="保存订单"
        close={close}
        done={(row) => {
          notify('订单已保存')
          go('/orders?id=' + row.order_id, { scrollTop: true })
        }}
      >
        {ctx.params.get('ticket') && (
          <p className="hint">
            关联咨询 <span className="mono">{ctx.params.get('ticket')}</span> · 请核对外部实付金额和来源
          </p>
        )}
        <div className="od-pair">
          <Field title="订单号">
            <Input name="order_id" required {...code} placeholder="例如 DE-1001" />
          </Field>
          <Field title="顾客编号（选填）">
            <Input name="customer_ref" maxLength={100} placeholder="店铺内的顾客标识" />
          </Field>
          <Field title="支付日期">
            <Input name="paid_at" {...dateProps()} />
          </Field>
          <Field title="履约状态">
            <Options
              values={{ paid: '已支付，待发货', shipped: '已发货', delivered: '已签收' }}
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            />
          </Field>
          {status !== 'paid' && (
            <>
              <ShippingFields />
              <Field title="发货日期">
                <Input name="shipped_at" {...dateProps()} />
              </Field>
            </>
          )}
          {status === 'delivered' && (
            <Field title="签收日期">
              <Input name="delivered_at" {...dateProps()} />
            </Field>
          )}
        </div>
        <div className="od-between">
          <h3>商品明细</h3>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={lines.length >= 100}
            onClick={() => setLines((old) => [...old, makeLine(nextLine.current++, sku)])}
          >
            <Plus />
            添加商品
          </Button>
        </div>
        {lines.map((line, index) => (
          <div className="od-line" key={line.id}>
            <div className="od-between">
              <strong>商品 {index + 1}</strong>
              <span className="ml-auto font-semibold">{money(lineSubtotal(line))}</span>
              {lines.length > 1 && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={'移除商品 ' + (index + 1)}
                  onClick={() => setLines((old) => old.filter((l) => l.id !== line.id))}
                >
                  <Trash2 />
                </Button>
              )}
            </div>
            <div className="od-pair">
              <Field title="商品">
                <Select
                  value={line.sku}
                  onChange={(e) => {
                    const nextSku = e.target.value
                    change(line.id, {
                      sku: nextSku,
                      unit: euros(products.find((p) => p.sku === nextSku)?.price_cents),
                      plan_id: nextSku === line.sku ? line.plan_id : '',
                    })
                  }}
                >
                  {products.map((p) => (
                    <option value={p.sku} key={p.sku}>
                      {p.sku} · {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="grid grid-cols-2 gap-2">
                <Field title="件数">
                  <Input
                    type="number"
                    min="1"
                    max="10000"
                    required
                    value={line.quantity}
                    onChange={(e) => change(line.id, { quantity: e.target.value })}
                  />
                </Field>
                <Field title="实付单价 (€)">
                  <Input
                    {...amountProps}
                    max="1000000"
                    value={line.unit}
                    onChange={(e) => change(line.id, { unit: e.target.value })}
                  />
                </Field>
              </div>
            </div>
            <Field title="归因方案（选填）">
              <Input
                {...code}
                list={line.sku === sku ? 'od-campaigns' : undefined}
                value={line.plan_id}
                placeholder={line.sku === sku ? '选择或输入 PLAN 编号' : '输入此商品的 PLAN 编号'}
                onChange={(e) => change(line.id, { plan_id: e.target.value })}
              />
            </Field>
          </div>
        ))}
        <datalist id="od-campaigns">
          {campaigns.data?.items.map((item) => (
            <option key={item.plan_id} value={item.plan_id}>
              {item.name} · {item.starts_on} 至 {item.ends_on || '长期'}
            </option>
          ))}
        </datalist>
        {campaigns.error && <p className="muted">推广列表暂不可用，可手动输入方案编号。</p>}
        <div className="od-between od-total">
          <span>订单实付合计</span>
          <strong>{money(total)}</strong>
        </div>
      </Submit>
    </Modal>
  )
}

function ImportOrders({ ctx, close }) {
  const [text, setText] = useState('')
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  function replace(value) {
    setText(value)
    setError('')
    setPreview(null)
  }
  async function choose(file) {
    if (!file) return
    setBusy(true)
    replace('')
    try {
      if (file.size > 65536) throw new Error('文件过大，请拆分后再导入。')
      replace(await file.text())
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  async function check() {
    setBusy(true)
    setError('')
    try {
      if (new TextEncoder().encode(JSON.stringify({ csv: text })).length > 65536)
        throw new Error('请求超过 64 KB，请拆分文件。')
      setPreview(await ctx.api('orders/preview', { csv: text }))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      wide
      lockOutside
      title="导入 CSV"
      sub="每行一种商品，同一订单号将合并。金额用整数欧分，日期用 YYYY-MM-DD。每批最多 500 行，提交内容不超过 64 KB。"
      close={close}
    >
      <Submit
        ctx={ctx}
        submit="确认导入"
        close={close}
        disabled={busy || !preview?.valid || !preview.created}
        build={() => ['orders/import', { csv: text }]}
        done={(result) => {
          ctx.notify('已导入 ' + result.created + ' 笔订单，跳过 ' + result.skipped + ' 笔')
          close()
        }}
      >
        <div className="od-between">
          <strong>UTF-8 · 逗号分隔</strong>
          <Button type="button" variant="outline" size="sm" asChild>
            <a download href="/api/orders/template">
              <Download />
              下载模板
            </a>
          </Button>
        </div>
        <Input
          type="file"
          aria-label="选择 CSV 文件"
          disabled={busy}
          accept=".csv,text/csv"
          onChange={(e) => choose(e.target.files?.[0])}
        />
        <Field title="CSV 内容">
          <Textarea
            disabled={busy}
            className="font-mono text-xs"
            placeholder="也可以直接粘贴带表头的 CSV 内容"
            rows={5}
            value={text}
            onChange={(e) => replace(e.target.value)}
          />
        </Field>
        <div>
          <Button type="button" variant="outline" disabled={busy || !text.trim()} onClick={check}>
            {busy ? '正在校验…' : '预览导入'}
          </Button>
        </div>
        <Problem text={error} />
        {preview && (
          <div className="od-line">
            <strong>
              {preview.valid
                ? '预计新增 ' + preview.created + ' 笔，跳过 ' + preview.skipped + ' 笔'
                : '有 ' + preview.errors.length + ' 处错误，整批暂未导入'}
            </strong>
            <div className="max-h-44 overflow-auto">
              {preview.errors.map((message, i) => (
                <Problem key={i} text={message} />
              ))}
              {preview.orders.map((o) => (
                <div className="od-between py-1" key={o.order_id}>
                  <span>
                    <span className="mono">{o.order_id}</span> ·{' '}
                    {o.duplicate ? '已存在' : states[o.status]}
                  </span>
                  <span>{money(o.gross_cents)}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </Submit>
    </Modal>
  )
}

function ShippingFields() {
  return (
    <>
      <Field title="承运商">
        <Input required name="carrier" maxLength={60} placeholder="例如 DHL" />
      </Field>
      <Field title="运单号">
        <Input required name="tracking_no" {...code} />
      </Field>
    </>
  )
}

function List({ ctx, returns }) {
  const { sku, canEdit, go, params } = ctx
  const section = returns ? 'returns' : 'orders'
  const statusMap = returns ? phases : states
  const initialScope = params.has('scope') ? params.get('scope') || '' : sku
  const initialStatus = params.get('status') || ''
  const initialQ = params.get('q') || ''
  const initialOffset = Math.max(0, Number(params.get('offset') || 0) || 0)

  const [scope, setScope] = useState(initialScope)
  const [status, setStatus] = useState(initialStatus)
  const [search, setSearch] = useState(initialQ)
  const [query, setQuery] = useState(initialQ)
  const [offset, setOffset] = useState(initialOffset)
  const [csv, setCsv] = useState(false)

  // 同步外部跳转带入的筛选参数（例如从首页今日待办进入）
  useEffect(() => {
    const urlStatus = params.get('status') || ''
    if (urlStatus !== status) {
      setStatus(urlStatus)
      setOffset(0)
    }
  }, [params.get('status')])

  useEffect(() => {
    const timer = setTimeout(() => {
      const next = search.trim()
      if (next !== query) {
        setOffset(0)
        setQuery(next)
      }
    }, 250)
    return () => clearTimeout(timer)
  }, [search, query])

  // 将当前列表筛选状态保存至 sessionStorage，便于从详情返回时恢复上下文
  useEffect(() => {
    const qs = new URLSearchParams()
    if (query) qs.set('q', query)
    if (status) qs.set('status', status)
    if (scope !== sku) qs.set('scope', scope)
    if (offset) qs.set('offset', String(offset))
    sessionStorage.setItem('cupdesk.list.' + section, qs.toString())
  }, [section, query, status, scope, sku, offset])

  const filters = new URLSearchParams({ q: query, status, limit: PAGE_SIZE, offset })
  if (scope) filters.set('sku', scope)
  const result = useLoad(ctx, section + '?' + filters)
  const data = result.data

  const pageTotal = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1
  const pageCurrent = Math.floor(offset / PAGE_SIZE) + 1
  const rangeStart = data?.total ? offset + 1 : 0
  const rangeEnd = data?.total ? Math.min(offset + data.items.length, data.total) : 0

  function resetFilters() {
    setSearch('')
    setQuery('')
    setStatus('')
    setScope(sku)
    setOffset(0)
    go('/' + section, { replace: true, keepScroll: true })
  }

  return (
    <>
      <div className="od-toolbar">
        <div className="search-box od-search">
          <Search size={16} aria-hidden="true" />
          <Input
            type="search"
            aria-label={returns ? '搜索售后' : '搜索订单'}
            placeholder={returns ? '售后号、订单号或工单号' : '订单号、顾客编号或运单号'}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Options
          aria-label="商品范围"
          values={{ [sku]: sku, '': '全店商品' }}
          value={scope}
          onChange={(e) => {
            setScope(e.target.value)
            setOffset(0)
          }}
        />
        <Options
          aria-label="状态筛选"
          values={{ '': '全部状态', ...statusMap }}
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setOffset(0)
          }}
        />
        <div className="od-actions ml-auto">
          {!returns && (
            <Button asChild variant="outline">
              <a
                download
                href={'/api/orders/export' + (scope ? '?sku=' + scope : '')}
                title="按商品范围导出完整订单，不限搜索和状态"
              >
                <Download />
                导出 CSV
              </a>
            </Button>
          )}
          {!returns && canEdit && (
            <Button variant="outline" onClick={() => setCsv(true)}>
              <FileUp />
              导入 CSV
            </Button>
          )}
          {canEdit && (
            <Button onClick={() => go('/' + section + '?create=1')}>
              <Plus />
              {returns ? '发起售后' : '录入订单'}
            </Button>
          )}
        </div>
      </div>

      <div className="filter-pills" role="group" aria-label="快捷状态筛选">
        <button
          type="button"
          className="filter-pill"
          aria-pressed={status === ''}
          onClick={() => {
            setStatus('')
            setOffset(0)
          }}
        >
          全部
        </button>
        {Object.entries(statusMap).map(([key, label]) => (
          <button
            type="button"
            key={key}
            className="filter-pill"
            aria-pressed={status === key}
            onClick={() => {
              setStatus(key)
              setOffset(0)
            }}
          >
            {label}
          </button>
        ))}
      </div>

      <Card className="od-list">
        <div className="od-between od-list-heading">
          <h3>
            {returns ? '售后申请' : '订单明细'}
            {data && <span className="od-count">{data.total}</span>}
          </h3>
          <span className="muted mono">{scope || '全店'} · EUR</span>
        </div>
        {!data ? (
          <div className="p-5">
            <Read error={result.error} onRetry={result.retry} rows={4} />
          </div>
        ) : !data.items.length ? (
          <div className="od-empty-wrap">
            <Empty
              icon={returns ? RotateCcw : Package}
              title={search || status ? '没有匹配的记录' : returns ? '暂无售后申请' : '暂无订单'}
              sub={
                search || status
                  ? '当前筛选条件下没有记录，可清除筛选或更换关键词。'
                  : returns
                    ? '商品签收后，可从订单详情发起退换货。'
                    : '录入已支付订单或导入 CSV 后，在此跟进履约进度。'
              }
              action={
                search || status ? (
                  <Button variant="outline" onClick={resetFilters}>
                    重置筛选
                  </Button>
                ) : returns ? (
                  <Button variant="outline" onClick={() => go('/orders')}>
                    查看订单
                    <ArrowRight />
                  </Button>
                ) : null
              }
            />
          </div>
        ) : (
          <div role="table" aria-label={returns ? '售后申请列表' : '订单列表'}>
            <div className="od-row od-labels" role="row">
              {(returns
                ? ['售后号 / 订单号', '类型 / 原因', '申请时间', '状态', '金额']
                : ['订单号 / 顾客', '商品', '支付日期', '履约状态', '实付金额']
              ).map((label) => (
                <span key={label} role="columnheader">
                  {label}
                </span>
              ))}
              <span role="columnheader" className="sr-only">
                进入详情
              </span>
            </div>
            <div role="rowgroup">
              {data.items.map((row) => {
                const id = returns ? row.return_id : row.order_id
                const lines = row.lines
                return (
                  <button
                    type="button"
                    role="row"
                    className="od-row od-record"
                    key={id}
                    onClick={() => go('/' + section + '?id=' + id, { scrollTop: true })}
                  >
                    <span className="od-id" role="cell">
                      <strong className="mono">{id}</strong>
                      <small className={returns ? 'mono' : ''}>
                        {returns ? row.order_id : row.customer_ref || '—'}
                      </small>
                    </span>
                    <span className="od-product" role="cell">
                      {returns ? (
                        <>
                          {row.kind === 'refund' ? '退货退款' : '换货'} · {reasons[row.reason]}
                          <small className="mono">
                            {row.sku} × {row.quantity}
                          </small>
                        </>
                      ) : (
                        <>
                          <span className="mono">{lines[0].sku}</span>
                          {lines.length > 1 ? ' 等 ' + lines.length + ' 行' : ''}
                          <small>
                            共 {lines.reduce((n, l) => n + l.quantity, 0)} 件
                            {row.returns.length ? ' · 有售后' : ''}
                          </small>
                        </>
                      )}
                    </span>
                    <span className="od-when" role="cell">
                      {returns ? fullDateTime(row.created_at) : row.paid_at}
                    </span>
                    <span className="od-stage" role="cell">
                      <Status value={row.status} context={returns ? 'return' : undefined} />
                    </span>
                    <span className="od-value" role="cell">
                      {returns && row.kind === 'exchange'
                        ? '—'
                        : money(returns ? row.refund_cents : row.gross_cents)}
                      {!returns && row.refund_cents > 0 && <small>已退 {money(row.refund_cents)}</small>}
                    </span>
                    <ChevronRight className="od-open" size={16} aria-hidden="true" />
                  </button>
                )
              })}
            </div>
          </div>
        )}
        {data && (offset > 0 || data.total > PAGE_SIZE) && (
          <div className="od-between od-pages">
            <span>
              第 {pageCurrent} / {pageTotal} 页 · 显示 {rangeStart}–{rangeEnd} / 共 {data.total} 条
            </span>
            <div className="od-actions">
              <Button
                aria-label="上一页"
                variant="outline"
                size="icon"
                disabled={!offset}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                <ChevronLeft />
              </Button>
              <Button
                aria-label="下一页"
                variant="outline"
                size="icon"
                disabled={offset + PAGE_SIZE >= data.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                <ChevronRight />
              </Button>
            </div>
          </div>
        )}
      </Card>
      {canEdit && !returns && params.get('create') === '1' && (
        <Register ctx={ctx} close={() => go('/orders', { keepScroll: true })} />
      )}
      {canEdit && csv && <ImportOrders ctx={ctx} close={() => setCsv(false)} />}
    </>
  )
}

function HistoryPanel({ events }) {
  return (
    <Card className="od-panel">
      <h3>
        <History size={17} aria-hidden="true" />
        操作记录
      </h3>
      <ol className="od-history">
        {[...events].reverse().map((event) => (
          <li key={event.id}>
            <div className="od-between">
              <strong>{actions[event.action] || event.action}</strong>
              <small>
                {event.actor} · {fullDateTime(event.at)}
              </small>
            </div>
            <p>{event.note}</p>
          </li>
        ))}
      </ol>
    </Card>
  )
}

function Fulfillment({ ctx, order, dialog, close }) {
  const { kind, parcel } = dialog
  const path = 'orders/' + order.order_id
  const names = { ship: '登记发货', cancel: '取消订单', track: '新增轨迹', deliver: '登记签收' }
  const open = order.lines.filter((line) => line.shipped_qty < line.quantity)
  function build(fields) {
    if (kind === 'ship') {
      const lines = open
        .map((item) => ({ line_id: item.line_id, quantity: Number(fields['qty' + item.line_id]) }))
        .filter((item) => item.quantity > 0)
      if (!lines.length) throw new Error('请至少填写一件待发商品。')
      const { carrier, tracking_no, shipped_at } = fields
      return [path + '/ship', { carrier, tracking_no, shipped_at, lines }]
    }
    return [path + (parcel ? '/shipments/' + parcel.shipment_id : '') + '/' + kind, fields]
  }
  const last = parcel?.tracking.at(-1)?.date
  return (
    <Modal
      wide
      lockOutside
      close={close}
      title={names[kind]}
      sub={parcel ? parcel.carrier + ' · ' + parcel.tracking_no : order.order_id}
    >
      <Submit
        ctx={ctx}
        build={build}
        close={close}
        done={() => {
          ctx.notify('已保存履约记录')
          close()
        }}
        danger={kind === 'cancel'}
        submit={kind === 'cancel' ? '确认取消订单' : '确认保存'}
      >
        {kind === 'ship' && (
          <>
            <div className="od-pair">
              <ShippingFields />
            </div>
            <Field title="发货日期">
              <Input {...dateProps()} min={order.paid_at} name="shipped_at" />
            </Field>
            <div className="od-line">
              <strong>本包裹件数</strong>
              <p className="muted">不随此包裹发出的商品请填 0。</p>
              {open.map((item) => (
                <label className="od-between" key={item.line_id}>
                  <span>
                    <span className="mono">
                      #{item.line_id} · {item.sku}
                    </span>
                    <small>待发 {item.quantity - item.shipped_qty} 件</small>
                  </span>
                  <Input
                    required
                    name={'qty' + item.line_id}
                    type="number"
                    className="max-w-24"
                    min={0}
                    max={item.quantity - item.shipped_qty}
                    defaultValue={item.quantity - item.shipped_qty}
                  />
                </label>
              ))}
            </div>
          </>
        )}
        {kind === 'deliver' && (
          <Field title="签收日期">
            <Input {...dateProps()} name="delivered_at" min={last} />
          </Field>
        )}
        {kind === 'track' && (
          <Field title="物流日期">
            <Input {...dateProps()} name="date" min={last} />
          </Field>
        )}
        {kind === 'cancel' && (
          <p className="error" role="alert">
            取消后订单将停止履约并退出销售统计。请先在原支付渠道处理款项，这里不会发起退款。
          </p>
        )}
        {(kind === 'track' || kind === 'cancel') && (
          <Field title={kind === 'track' ? '轨迹说明' : '取消原因'}>
            <Textarea required name="note" maxLength={500} />
          </Field>
        )}
      </Submit>
    </Modal>
  )
}

function OrderDetail({ ctx, row }) {
  const [dialog, setDialog] = useState(null)
  const { canEdit, go } = ctx
  return (
    <>
      <div className="od-between">
        <div className="od-actions">
          <h2 className="mono">{row.order_id}</h2>
          {row.source_ticket_id && (
            <button
              type="button"
              className="ref mono"
              onClick={() => go('/support?id=' + row.source_ticket_id)}
            >
              查看 {row.source_ticket_id}
            </button>
          )}
          <Status value={row.status} />
        </div>
        {canEdit && (
          <div className="od-actions">
            {row.status === 'paid' && (
              <Button variant="outline" onClick={() => setDialog({ kind: 'cancel' })}>
                取消订单
              </Button>
            )}
            {row.lines.some((l) => l.available_qty > 0) && (
              <Button variant="outline" onClick={() => go('/returns?order=' + row.order_id)}>
                <RotateCcw />
                发起售后
              </Button>
            )}
            {['paid', 'partial'].includes(row.status) && (
              <Button onClick={() => setDialog({ kind: 'ship' })}>
                <Truck />
                登记发货
              </Button>
            )}
          </div>
        )}
      </div>
      <div className="od-detail">
        <div className="od-stack">
          <Card className="od-panel">
            <div className="od-between">
              <h3>
                <Package size={17} aria-hidden="true" />
                商品明细
              </h3>
              <small>
                {row.paid_at} 支付{row.customer_ref ? ' · ' + row.customer_ref : ''}
              </small>
            </div>
            {row.lines.map((line) => (
              <div key={line.line_id} className="od-divider">
                <div className="od-between">
                  <strong className="mono">
                    #{line.line_id} · {line.sku}
                  </strong>
                  <span className="od-amount-pair">
                    <span className="muted">
                      {money(line.unit_cents)} × {line.quantity}
                    </span>
                    <b>{money(line.gross_cents)}</b>
                  </span>
                </div>
                <div className="od-actions">
                  <span className="muted">
                    {ctx.products.find((p) => p.sku === line.sku)?.name || line.sku}
                  </span>
                  {line.plan_id && (
                    <button
                      type="button"
                      className="ref mono text-xs"
                      onClick={() => go('/ads?plan=' + line.plan_id)}
                    >
                      来源 {line.plan_id}
                    </button>
                  )}
                </div>
                <div className="od-meta-chips">
                  <span>已发 {line.shipped_qty}</span>
                  <span>签收 {line.delivered_qty}</span>
                  <span>可售后 {line.available_qty}</span>
                  {line.refund_cents > 0 && <span className="red-text">已退 {money(line.refund_cents)}</span>}
                </div>
              </div>
            ))}
            <div className="od-between od-total">
              <span>{row.status === 'cancelled' ? '原实付金额' : '订单实付'}</span>
              <strong>{money(row.gross_cents)}</strong>
            </div>
            {row.refund_cents > 0 && (
              <div className="od-between">
                <span className="muted">已退款 {money(row.refund_cents)}</span>
                <strong>净额 {money(row.gross_cents - row.refund_cents)}</strong>
              </div>
            )}
          </Card>
          <Card className="od-panel">
            <h3>
              <Truck size={17} aria-hidden="true" />
              物流包裹 <span className="od-count">{row.shipments.length}</span>
            </h3>
            {!row.shipments.length && (
              <p className="muted">
                {row.status === 'cancelled' ? '订单已取消。' : '尚未登记发货，可分多个包裹寄出。'}
              </p>
            )}
            {row.shipments.map((parcel) => (
              <div key={parcel.shipment_id} className="od-divider">
                <div className="od-between">
                  <strong className="mono">
                    {parcel.carrier} · {parcel.tracking_no}
                  </strong>
                  <Status value={parcel.delivered_at ? 'delivered' : 'shipped'} />
                </div>
                <div className="od-meta-chips">
                  {parcel.lines.map((line) => (
                    <span className="mono" key={line.line_id}>
                      #{line.line_id} {row.lines.find((l) => l.line_id === line.line_id)?.sku} ×{' '}
                      {line.quantity}
                    </span>
                  ))}
                </div>
                <ol className="od-tracking">
                  {parcel.tracking.map((item, i) => (
                    <li key={i}>
                      <time>{item.date}</time>
                      <span>{i === 0 ? '已发货' : item.note}</span>
                    </li>
                  ))}
                </ol>
                {!parcel.delivered_at && canEdit && (
                  <div className="od-actions">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setDialog({ kind: 'track', parcel })}
                    >
                      新增轨迹
                    </Button>
                    <Button size="sm" onClick={() => setDialog({ kind: 'deliver', parcel })}>
                      <PackageCheck />
                      登记签收
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </Card>
        </div>
        <div className="od-stack">
          {!!row.returns.length && (
            <Card className="od-panel">
              <h3>
                <RotateCcw size={17} aria-hidden="true" />
                关联售后
              </h3>
              {row.returns.map((item) => (
                <button
                  type="button"
                  className="od-between od-jump"
                  key={item.return_id}
                  onClick={() => go('/returns?id=' + item.return_id, { scrollTop: true })}
                >
                  <span className="mono">{item.return_id}</span>
                  <Status value={item.status} context="return" />
                </button>
              ))}
            </Card>
          )}
          <HistoryPanel events={row.events} />
        </div>
      </div>
      {dialog && <Fulfillment ctx={ctx} order={row} dialog={dialog} close={() => setDialog(null)} />}
    </>
  )
}

function ApplyReturn({ ctx, order, ticket }) {
  const available = order.lines.filter((l) => l.available_qty > 0)
  const first = available.find((l) => l.sku === ctx.sku) || available[0]
  const [selected, setSelected] = useState(first?.line_id)
  const line = available.find((l) => l.line_id === selected)
  const [kind, setKind] = useState('refund')
  const [count, setCount] = useState(1)
  const [receipt, setReceipt] = useState(ticket)
  const mismatch = !!receipt.trim() && ctx.sku !== line?.sku
  function build(fields) {
    return [
      'returns',
      {
        order_id: order.order_id,
        line_id: line.line_id,
        kind,
        quantity: Number(count),
        refund_cents: kind === 'refund' ? cents(fields.amount) : 0,
        reason: fields.reason,
        evidence: fields.evidence,
        ticket_id: receipt.trim() || null,
      },
    ]
  }
  return (
    <Card className="od-panel">
      <div className="od-between">
        <h3 className="mono">{order.order_id}</h3>
        <Status value={order.status} />
      </div>
      {!line ? (
        <div className="od-stack">
          <p className="muted">该订单暂无可申请的商品。请检查包裹签收情况和已有售后记录。</p>
          <div>
            <Button variant="link" className="px-0" onClick={() => ctx.go('/orders?id=' + order.order_id)}>
              查看订单
              <ArrowRight />
            </Button>
          </div>
        </div>
      ) : (
        <Submit
          ctx={ctx}
          submit="提交申请"
          build={build}
          disabled={mismatch}
          done={(row) => {
            ctx.notify('售后申请已提交，等待审核。')
            ctx.go('/returns?id=' + row.return_id, { scrollTop: true })
          }}
        >
          <Field title="订单商品">
            <Select
              value={selected}
              onChange={(e) => {
                setSelected(Number(e.target.value))
                setCount(1)
              }}
            >
              {available.map((l) => (
                <option key={l.line_id} value={l.line_id}>
                  #{l.line_id} · {l.sku} · {money(l.unit_cents)} / 件 · 可申请 {l.available_qty} 件
                </option>
              ))}
            </Select>
          </Field>
          <div className="od-pair">
            <Field title="售后类型">
              <Options
                values={{ refund: '退货退款', exchange: '换货' }}
                value={kind}
                onChange={(e) => setKind(e.target.value)}
              />
            </Field>
            <Field title="申请件数">
              <Input
                required
                type="number"
                min={1}
                max={line.available_qty}
                value={count}
                onChange={(e) => setCount(e.target.value)}
              />
            </Field>
            {kind === 'refund' && (
              <Field title="退款金额 (€)">
                <Input
                  key={selected + '-' + count}
                  name="amount"
                  {...amountProps}
                  defaultValue={euros(line.unit_cents * Number(count))}
                  max={euros(line.unit_cents * Number(count))}
                />
              </Field>
            )}
            <Field title="原因分类">
              <Options name="reason" values={reasons} />
            </Field>
          </div>
          <Field title="凭证说明">
            <Textarea
              name="evidence"
              required
              maxLength={1000}
              placeholder="说明商品情况和已核实的照片、物流记录等凭证"
            />
          </Field>
          <Field title={'关联客服工单（选填） · ' + ctx.sku}>
            <Input
              {...code}
              value={receipt}
              onChange={(e) => setReceipt(e.target.value)}
              placeholder="CS-…"
            />
          </Field>
          <Problem text={mismatch ? '工单需与订单商品一致。请切换至对应商品，或清空工单号。' : ''} />
          <p className="explain">
            最近签收于 {line.last_delivery}
            。系统根据签收时间、原因与凭证做初筛，所有申请都需人工审核。
          </p>
        </Submit>
      )}
    </Card>
  )
}

function NewReturn({ ctx }) {
  const oid = ctx.params.get('order') || ''
  const ticket = ctx.params.get('ticket') || ''
  const result = useLoad(ctx, oid ? 'orders/' + encodeURIComponent(oid) : '')
  function find(e) {
    e.preventDefault()
    const id = new FormData(e.currentTarget).get('order_id').trim().toUpperCase()
    if (id === oid) result.retry()
    else
      ctx.go(
        '/returns?order=' +
          encodeURIComponent(id) +
          (ticket ? '&ticket=' + encodeURIComponent(ticket) : ''),
      )
  }
  return (
    <div className="od-stack max-w-2xl">
      <h2>发起售后</h2>
      <form className="od-actions items-end" onSubmit={find}>
        <Input
          aria-label="订单号"
          name="order_id"
          type="search"
          className="min-w-32 flex-1"
          defaultValue={oid}
          required
          {...code}
          placeholder="输入原订单号"
        />
        <Button type="submit" variant="outline">
          <Search />
          查询订单
        </Button>
      </form>
      {oid &&
        (result.data ? (
          <ApplyReturn key={oid} ctx={ctx} order={result.data} ticket={ticket} />
        ) : (
          <Read error={result.error} onRetry={result.retry} rows={4} />
        ))}
    </div>
  )
}

function ReturnDetail({ ctx, row }) {
  const [dialog, setDialog] = useState('')
  const review = dialog === '审核售后'
  const refund = row.kind === 'refund'
  function build(fields) {
    return ['returns/' + row.return_id + (review ? '/review' : '/complete'), fields]
  }
  return (
    <>
      <div className="od-between">
        <div className="od-actions">
          <h2 className="mono">{row.return_id}</h2>
          <Status value={row.status} context="return" />
        </div>
        {ctx.canReview && row.status === 'pending' && (
          <Button onClick={() => setDialog('审核售后')}>
            <CircleCheck />
            审核售后
          </Button>
        )}
        {ctx.canEdit && row.status === 'approved' && (
          <Button onClick={() => setDialog(refund ? '登记退款回执' : '登记换货回执')}>
            <CircleCheck />
            {refund ? '登记退款回执' : '登记换货回执'}
          </Button>
        )}
      </div>
      <div className="od-detail">
        <Card className="od-panel">
          <div className="od-between">
            <h3>{refund ? '退货退款' : '换货'}</h3>
            <Button
              variant="link"
              className="px-0"
              onClick={() => ctx.go('/orders?id=' + row.order_id, { scrollTop: true })}
            >
              原订单 {row.order_id}
              <ArrowRight />
            </Button>
          </div>
          <div className="od-between">
            <strong className="mono">
              #{row.line_id} · {row.sku} × {row.quantity}
            </strong>
            {refund && <b className="text-base">{money(row.refund_cents)}</b>}
          </div>
          <div className="od-line">
            <h3>{reasons[row.reason]}</h3>
            <p>{row.evidence}</p>
            {row.ticket_id && (
              <div>
                <button
                  type="button"
                  className="ref mono text-xs"
                  onClick={() => ctx.go('/support?id=' + row.ticket_id)}
                >
                  关联工单 {row.ticket_id}
                </button>
              </div>
            )}
          </div>
          <div className={row.assessment === 'verify' ? 'warn' : 'hint'}>
            <div className="od-actions mb-1">
              {row.assessment === 'verify' ? <Clock3 size={16} /> : <CircleCheck size={16} />}
              <strong>{row.assessment === 'verify' ? '待核实' : '初筛可受理'}</strong>
            </div>
            <p>{row.assessment_note}</p>
          </div>
          {row.review_note && (
            <p className="kv">
              <span>审核意见</span>
              <strong>{row.review_note}</strong>
            </p>
          )}
          {row.reference ? (
            <div className="od-divider">
              <p className="kv">
                <span>外部回执</span>
                <strong className="mono">{row.reference}</strong>
              </p>
              {row.tracking_no && (
                <p className="kv">
                  <span>换货包裹</span>
                  <strong className="mono">
                    {row.carrier} · {row.tracking_no}
                  </strong>
                </p>
              )}
            </div>
          ) : (
            row.status === 'approved' && (
              <p className="muted">
                已核准。请在外部渠道完成{refund ? '退款' : '换货发货'}后，再由运营人员登记回执。
              </p>
            )
          )}
        </Card>
        <HistoryPanel events={row.events} />
      </div>
      {dialog && (
        <Modal
          wide
          lockOutside
          title={dialog}
          sub={
            review
              ? '请结合原订单和凭证人工确认。审核不会自动退款或寄件。'
              : '仅记录已完成的外部操作。确认后将更新经营统计。'
          }
          close={() => setDialog('')}
        >
          <Submit
            ctx={ctx}
            build={build}
            close={() => setDialog('')}
            submit={review ? '确认审核' : '确认登记'}
            done={() => {
              setDialog('')
              ctx.notify(review ? '已保存审核结论' : '已登记外部回执')
            }}
          >
            <div className="factbox row">
              <strong className="mono">
                {row.sku} × {row.quantity}
              </strong>
              <strong>{refund ? '退款 ' + money(row.refund_cents) : '换货'}</strong>
            </div>
            {review ? (
              <Field title="审核结论">
                <Options
                  name="decision"
                  defaultValue=""
                  required
                  values={{ '': '请选择结论', approved: '核准', rejected: '驳回' }}
                />
              </Field>
            ) : (
              <>
                <Field title="外部流水回执号">
                  <Input name="reference" required {...code} />
                </Field>
                {!refund && (
                  <div className="od-pair">
                    <ShippingFields />
                  </div>
                )}
              </>
            )}
            <Field title={review ? '审核意见' : '处理说明（选填）'}>
              <Textarea name="note" required={review} maxLength={500} />
            </Field>
          </Submit>
        </Modal>
      )}
    </>
  )
}

export function Orders({ ctx, returns = false }) {
  const id = ctx.params.get('id')
  const section = returns ? 'returns' : 'orders'
  const starting =
    returns &&
    ctx.canEdit &&
    (ctx.params.has('order') || ctx.params.has('ticket') || ctx.params.get('create') === '1')
  const result = useLoad(ctx, id ? section + '/' + encodeURIComponent(id) : '')
  function backToList() {
    const saved = sessionStorage.getItem('cupdesk.list.' + section)
    ctx.go('/' + section + (saved ? '?' + saved : ''), { scrollTop: true })
  }
  return (
    <section className="od-ui od-stack" key={ctx.sku + '-' + section}>
      {(id || starting) && (
        <div>
          <Button variant="ghost" className="px-2 -ml-2" onClick={backToList}>
            <ArrowLeft />
            返回{returns ? '售后' : '订单'}列表
          </Button>
        </div>
      )}
      {id ? (
        result.data ? (
          returns ? (
            <ReturnDetail ctx={ctx} row={result.data} />
          ) : (
            <OrderDetail ctx={ctx} row={result.data} />
          )
        ) : (
          <Read error={result.error} onRetry={result.retry} rows={4} />
        )
      ) : starting ? (
        <NewReturn key={ctx.params.toString()} ctx={ctx} />
      ) : (
        <List ctx={ctx} returns={returns} />
      )}
    </section>
  )
}
