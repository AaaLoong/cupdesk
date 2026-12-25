import { useState } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  ArrowDownRight,
  ShoppingBag,
  TicketPercent,
  Wallet,
  TrendingUp,
  Package,
  MessagesSquare,
  PackageCheck,
  Megaphone,
  FileDown,
  Plus,
  ChevronRight,
} from 'lucide-react'
import {
  Panel,
  Card,
  Select,
  Input,
  Button,
  Field,
  Empty,
  Table,
  TableHeader,
  TableHead,
  TableBody,
  TableRow,
  TableCell,
  Status,
  Read,
  Arrow,
  berlin,
  dayAgo,
  useLoad,
  money,
  pct,
} from './shared'
import { CupArt } from './Public'
import Weekly from './Weekly'

const reasons = {
  wrong_item: '错发',
  damaged: '运输破损',
  quality: '产品质量',
  changed_mind: '改变主意',
  other: '其他',
}

const seriesMeta = {
  net_cents: { label: '净销售额', stroke: '#0f6254', fill: '#10a37f' },
  spend_cents: { label: '广告消耗', stroke: '#b86d0b', fill: '#d98a1c' },
  refund_cents: { label: '退款金额', stroke: '#b43426', fill: '#d64c3d' },
}

function Trend({ days }) {
  const [index, setIndex] = useState(null)
  const [field, choose] = useState('net_cents')
  const meta = seriesMeta[field]
  const shown = days.map((d) => d[field] / 100)
  const max = Math.max(...shown, 1)
  const step = 10 ** Math.floor(Math.log10(max))
  const cap = Math.ceil(max / step / 4) * 4 * step
  const left = 60,
    right = 664,
    span = right - left
  const x = (i) => (days.length === 1 ? left + span / 2 : left + (span * i) / (days.length - 1))
  const y = (i) => 193 - (168 * shown[i]) / cap
  const path = shown.map((_, i) => (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(i).toFixed(1)).join(' ')
  const cols = [...new Set([0, 1, 2, 3, 4].map((i) => Math.round(((days.length - 1) * i) / 4)))]
  const hasData = days.some((d) => d.orders || d.spend_cents || d.clicks || d.refund_cents)
  const activeDay = index != null ? days[index] : null
  const totalSelected = days.reduce((s, d) => s + d[field], 0)
  const peakVal = Math.max(...days.map((d) => d[field]), 0)

  function pickFromPointer(e) {
    const b = e.currentTarget.getBoundingClientRect()
    const svgX = ((e.clientX - b.left) / b.width) * 680
    const next = Math.max(
      0,
      Math.min(days.length - 1, Math.round(((svgX - left) / span) * (days.length - 1))),
    )
    setIndex(next)
  }

  function onKey(e) {
    if (!days.length) return
    if (e.key === 'ArrowRight') {
      e.preventDefault()
      setIndex((i) => (i == null ? 0 : Math.min(days.length - 1, i + 1)))
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault()
      setIndex((i) => (i == null ? days.length - 1 : Math.max(0, i - 1)))
    } else if (e.key === 'Home') {
      e.preventDefault()
      setIndex(0)
    } else if (e.key === 'End') {
      e.preventDefault()
      setIndex(days.length - 1)
    } else if (e.key === 'Escape') {
      setIndex(null)
    }
  }

  return (
    <Panel
      title="经营趋势"
      sub="按柏林当地付款日归集 · 支持鼠标悬停或左右方向键逐日查看"
      action={
        <Select aria-label="趋势指标" value={field} onChange={(e) => choose(e.target.value)}>
          <option value="net_cents">净销售额</option>
          <option value="spend_cents">广告消耗</option>
          <option value="refund_cents">退款金额</option>
        </Select>
      }
    >
      <div className="trend">
        <div className="trend-readout" aria-live="polite">
          {activeDay ? (
            <>
              <span>
                <span className="mono">{activeDay.day}</span> · {meta.label}{' '}
                <strong>{money(activeDay[field])}</strong>
              </span>
              <span>
                付款 {activeDay.orders} 笔 · 消耗 {money(activeDay.spend_cents)} · 退款{' '}
                {money(activeDay.refund_cents)}
              </span>
            </>
          ) : (
            <>
              <span>
                区间{meta.label}合计 <strong>{money(totalSelected)}</strong>
              </span>
              <span>单日峰值 {money(peakVal)}</span>
            </>
          )}
        </div>
        <div
          className="trend-svg-wrap"
          tabIndex={0}
          role="group"
          aria-label={'经营趋势折线图，当前指标：' + meta.label + '。使用左右方向键浏览每日数据。'}
          onKeyDown={onKey}
          onBlur={() => setIndex(null)}
        >
          <svg
            role="img"
            aria-label={'所选日期内每日' + meta.label + '，单位欧元'}
            viewBox="0 0 680 236"
            onPointerLeave={() => setIndex(null)}
            onPointerMove={pickFromPointer}
            onClick={pickFromPointer}
          >
            <defs>
              <linearGradient id={'fill-' + field} x1="0" y1="0" x2="0" y2="1">
                <stop stopColor={meta.fill} stopOpacity=".24" />
                <stop offset="100%" stopColor={meta.fill} stopOpacity=".01" />
              </linearGradient>
            </defs>
            {[0, 1, 2, 3, 4].map((i) => (
              <g key={i}>
                <path
                  d={'M' + left + ' ' + (193 - i * 42) + ' h' + span}
                  stroke="var(--line)"
                  strokeDasharray={i === 0 ? undefined : '4 5'}
                />
                <text x={left - 10} y={197 - i * 42} textAnchor="end">
                  {hasData
                    ? new Intl.NumberFormat('en-US', { notation: 'compact' }).format((cap * i) / 4)
                    : i === 0
                      ? '0'
                      : ''}
                </text>
              </g>
            ))}
            {cols.map((i) => (
              <text key={i} x={x(i)} y="224" textAnchor="middle">
                {days[i].day.slice(5).replace('-', '/')}
              </text>
            ))}
            {hasData && (
              <>
                <path
                  d={path + ' L' + x(days.length - 1).toFixed(1) + ' 193 L' + x(0).toFixed(1) + ' 193Z'}
                  fill={'url(#fill-' + field + ')'}
                />
                <path
                  d={path}
                  stroke={meta.stroke}
                  strokeWidth="2.8"
                  strokeLinejoin="round"
                  strokeLinecap="round"
                  fill="none"
                />
                {shown.length <= 32 &&
                  shown.map((_, i) => (
                    <circle
                      key={i}
                      cx={x(i)}
                      cy={y(i)}
                      r="3.2"
                      fill="white"
                      stroke={meta.stroke}
                      strokeWidth="2"
                    />
                  ))}
              </>
            )}
            {activeDay && (
              <g>
                <path
                  d={'M' + x(index) + ' 20 V193'}
                  stroke="#7f9a91"
                  strokeDasharray="3 3"
                  strokeWidth="1.2"
                />
                <circle
                  cx={x(index)}
                  cy={y(index)}
                  r="6"
                  fill={meta.stroke}
                  stroke="white"
                  strokeWidth="2.2"
                />
              </g>
            )}
          </svg>
          {!hasData && <span className="chart-empty">所选区间尚无订单或广告数据</span>}
        </div>
      </div>
    </Panel>
  )
}

function Cards({ data }) {
  const a = data.summary,
    b = data.previous
  const cells = [
    ['净销售额', money(a.net_cents), 'net_cents', Wallet, '销售额扣除已登记退款', 'tone-brand', false],
    [
      '付款订单',
      a.orders + ' 笔',
      'orders',
      ShoppingBag,
      a.units + ' 件 · 已退 ' + a.returned_units + ' 件',
      'tone-blue',
      false,
    ],
    [
      '广告消耗',
      money(a.spend_cents),
      'spend_cents',
      Megaphone,
      a.clicks + ' 点击 · ' + a.impressions + ' 展示',
      'tone-amber',
      true,
    ],
    [
      '净投产比',
      a.roas == null ? '—' : a.roas + '×',
      'roas',
      TrendingUp,
      '归因净额 ' + money(a.attributed_net_cents),
      'tone-emerald',
      false,
    ],
  ]
  return (
    <div className="kpis">
      {cells.map(([label, value, key, Icon, caption, tone, neutralDelta]) => {
        const delta = b[key] && a[key] != null ? ((a[key] - b[key]) / b[key]) * 100 : null
        const badgeClass =
          delta == null || delta === 0 || neutralDelta ? 'neutral' : delta > 0 ? 'up' : 'down'
        return (
          <Card className="kpi" key={key}>
            <div className="kpi-head">
              <span>{label}</span>
              <span className={'kpi-icon ' + tone} aria-hidden="true">
                <Icon size={16} />
              </span>
            </div>
            <strong className="kpi-value">{value}</strong>
            <div className="kpi-foot">
              <span>{caption}</span>
              {delta != null && (
                <span
                  className={'delta-badge ' + badgeClass}
                  title={'较上期 ' + (delta > 0 ? '+' : '') + delta.toFixed(1) + '%'}
                >
                  {delta > 0 ? <ArrowUpRight size={12} /> : delta < 0 ? <ArrowDownRight size={12} /> : null}
                  {Math.abs(delta).toFixed(1)}%
                </span>
              )}
            </div>
          </Card>
        )
      })}
    </div>
  )
}

function Queue({ ctx, data }) {
  const { go, state } = ctx
  const tasks = [
    [Package, '待发货订单', data.pending_ship, '/orders?status=paid'],
    [
      MessagesSquare,
      '待人工答复',
      state.tickets.filter((t) => t.status === 'needs_human_review').length,
      '/support?filter=needs_human_review',
    ],
    [PackageCheck, '待处理售后', data.pending_returns, '/returns?status=pending'],
    [
      TicketPercent,
      '待审批方案',
      state.plans.filter((t) => t.status === 'pending_review').length,
      '/ads?filter=pending_review',
    ],
  ]
  const totalOpen = tasks.reduce((sum, item) => sum + item[2], 0)
  return (
    <Panel
      title="今日待办"
      sub={totalOpen ? '共 ' + totalOpen + ' 项待跟进 · 点击直达已筛选队列' : '当前商品无积压待办'}
    >
      <div className="todo">
        {tasks.map(([Icon, label, count, url]) => (
          <button type="button" className="todo-item" key={url} onClick={() => go(url)}>
            <span className="chip" aria-hidden="true">
              <Icon size={17} />
            </span>
            <span>{label}</span>
            <b className={'todo-count ' + (count > 0 ? 'nonzero' : '')}>{count}</b>
            <ChevronRight size={15} aria-hidden="true" />
          </button>
        ))}
      </div>
    </Panel>
  )
}

function OrderTable({ ctx, items }) {
  const { go } = ctx
  return (
    <Panel
      className="recent-orders"
      title="最近订单"
      sub="整单实收金额 · 含当前商品"
      action={<Arrow onClick={() => go('/orders')}>查看全部</Arrow>}
    >
      {!items.length ? (
        <Empty
          title="这里将显示最近的交易"
          sub="可逐笔登记订单，也可以从店铺导入 CSV。"
          action={
            ctx.canEdit && (
              <Button variant="outline" onClick={() => go('/orders?create=1')}>
                录入第一笔订单
              </Button>
            )
          }
        />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>订单号</TableHead>
              <TableHead>付款日期</TableHead>
              <TableHead>顾客编号</TableHead>
              <TableHead>履约状态</TableHead>
              <TableHead className="num">实收金额</TableHead>
              <TableHead className="num">详情</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((o) => (
              <TableRow key={o.order_id}>
                <TableCell>
                  <button
                    type="button"
                    className="ref mono"
                    onClick={() => go('/orders?id=' + o.order_id)}
                  >
                    {o.order_id}
                  </button>
                </TableCell>
                <TableCell>{o.paid_at}</TableCell>
                <TableCell>{o.customer_ref || '—'}</TableCell>
                <TableCell>
                  <Status value={o.status} />
                </TableCell>
                <TableCell className="num">
                  {o.status === 'cancelled' ? '—' : money(o.gross_cents - o.refund_cents)}
                </TableCell>
                <TableCell className="num">
                  <Button
                    variant="ghost"
                    aria-label={'查看订单 ' + o.order_id}
                    size="icon"
                    onClick={() => go('/orders?id=' + o.order_id)}
                  >
                    <ArrowUpRight />
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Panel>
  )
}

function Details({ ctx, data }) {
  const m = data.summary
  const base = Math.max(m.gross_cents, m.spend_cents, Math.abs(m.margin_cents || 0), 1)
  const barWidth = (v) => (v == null ? 0 : Math.min(100, Math.max(v ? 3 : 0, (Math.abs(v) / base) * 100)))
  const breakdown = [
    ['付款销售额', money(m.gross_cents), barWidth(m.gross_cents), '#0f6254', false],
    ['已完成退款', '− ' + money(m.refund_cents), barWidth(m.refund_cents), '#c9493b', false],
    ['商品成本', money(m.cost_cents), barWidth(m.cost_cents), '#6c7c76', false],
    ['投放消耗', money(m.spend_cents), barWidth(m.spend_cents), '#c97a12', false],
    [
      '扣除成本和广告后的估算贡献',
      money(m.margin_cents),
      barWidth(m.margin_cents),
      m.margin_cents != null && m.margin_cents < 0 ? '#b43426' : '#168a62',
      true,
    ],
  ]

  return (
    <>
      <div className="wide-grid">
        <Panel title="净收入拆解" sub="所有金额以欧元计 · 比例条相对区间付款销售额绘制">
          <div className="waterfall">
            {breakdown.map(([label, text, width, color, isTotal]) => (
              <div className={'waterfall-row ' + (isTotal ? 'total' : '')} key={label}>
                <div className="waterfall-head">
                  <span>{label}</span>
                  <strong>{text}</strong>
                </div>
                <div className="waterfall-track" aria-hidden="true">
                  <svg className="waterfall-bar" viewBox="0 0 100 7" preserveAspectRatio="none">
                    {width > 0 && <rect x="0" y="0" width={width.toFixed(1)} height="7" fill={color} />}
                  </svg>
                </div>
              </div>
            ))}
          </div>
          <p className="explain">
            {m.missing_cost_lines
              ? m.missing_cost_lines + ' 行下单时未登记成本，暂不计算贡献。'
              : '成本按下单快照与未退货数量估算。未计税费、运费和换货损耗。'}
          </p>
        </Panel>
        <Panel
          title="售后原因"
          sub={'按付款订单追溯 · 退款占比 ' + pct(m.refund_pct)}
          action={<Arrow onClick={() => ctx.go('/returns')}>查看售后单</Arrow>}
        >
          {data.reasons.length ? (
            data.reasons.map((r) => (
              <p key={r.reason} className="kv">
                <span>
                  {reasons[r.reason] || r.reason} · {r.cases} 件
                </span>
                <b>{money(r.refund_cents)}</b>
              </p>
            ))
          ) : (
            <Empty title="该区间没有售后申请" sub="出现退换货退款后将按原因自动汇总。" />
          )}
        </Panel>
      </div>
      <Panel title="推广来源" sub="只按订单行明确关联的方案归因，访客打开商品页不计广告点击。">
        {data.channels.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>活动</TableHead>
                <TableHead className="num">浏览</TableHead>
                <TableHead className="num">点击 / 展示</TableHead>
                <TableHead className="num">点击率</TableHead>
                <TableHead className="num">订单</TableHead>
                <TableHead className="num">点击转化率</TableHead>
                <TableHead className="num">净销售额</TableHead>
                <TableHead className="num">消耗</TableHead>
                <TableHead className="num">净投产比</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.channels.map((c) => {
                const roasClass =
                  c.roas == null ? '' : c.roas >= 2 ? 'good' : c.roas >= 1 ? 'mid' : 'weak'
                return (
                  <TableRow key={c.plan_id || c.name}>
                    <TableCell>
                      {c.plan_id ? (
                        <button
                          type="button"
                          className="ref"
                          onClick={() => ctx.go('/ads?plan=' + c.plan_id)}
                        >
                          {c.name}
                        </button>
                      ) : (
                        c.name
                      )}
                    </TableCell>
                    <TableCell className="num">{c.views}</TableCell>
                    <TableCell className="num">
                      {c.clicks} / {c.impressions}
                    </TableCell>
                    <TableCell className="num">{pct(c.ctr_pct)}</TableCell>
                    <TableCell className="num">{c.orders}</TableCell>
                    <TableCell className="num">{pct(c.conversion_pct)}</TableCell>
                    <TableCell className="num">{money(c.net_cents)}</TableCell>
                    <TableCell className="num">{money(c.spend_cents)}</TableCell>
                    <TableCell className="num">
                      {c.roas == null ? (
                        '—'
                      ) : (
                        <span className={'roas-pill ' + roasClass}>{c.roas}×</span>
                      )}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        ) : (
          <Empty title="尚无推广来源记录" sub="发布活动页并关联订单后将自动归因统计。" />
        )}
        <p className="explain">
          净投产比 = 归因净销售额 ÷ 广告消耗。点击转化率 = 区间归因订单数 ÷ 登记点击数。缺少分母时显示
          —。按订单号去重，同一多行订单可能出现在多个来源中。
        </p>
      </Panel>
      <Panel title="订单行明细" sub="按原付款日统计，已取消订单不计入。退款完成后追溯到原订单。">
        {data.rows.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>订单号</TableHead>
                <TableHead>日期</TableHead>
                <TableHead>来源</TableHead>
                <TableHead className="num">数量</TableHead>
                <TableHead className="num">销售额</TableHead>
                <TableHead className="num">退款</TableHead>
                <TableHead className="num">净额</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows
                .slice()
                .reverse()
                .map((r) => (
                  <TableRow key={r.order_id + '-' + r.line_id}>
                    <TableCell>
                      <button
                        type="button"
                        className="ref mono"
                        onClick={() => ctx.go('/orders?id=' + r.order_id)}
                      >
                        {r.order_id} · {r.line_id}
                      </button>
                    </TableCell>
                    <TableCell>{r.paid_at}</TableCell>
                    <TableCell>
                      {r.plan_id ? (
                        <button
                          type="button"
                          className="ref mono"
                          onClick={() => ctx.go('/ads?plan=' + r.plan_id)}
                        >
                          {r.plan_id}
                        </button>
                      ) : (
                        <span className="muted">未归因</span>
                      )}
                    </TableCell>
                    <TableCell className="num">{r.quantity}</TableCell>
                    <TableCell className="num">{money(r.gross_cents)}</TableCell>
                    <TableCell className="num">{money(r.refund_cents)}</TableCell>
                    <TableCell className="num">{money(r.gross_cents - r.refund_cents)}</TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
        ) : (
          <Empty title="当前区间没有付款记录" />
        )}
      </Panel>
    </>
  )
}

export default function Overview({ ctx, details }) {
  const { api, sku, profile, go, revision, canEdit } = ctx
  const [period, setPeriod] = useState(30),
    [dates, setDates] = useState([dayAgo(29), berlin()])
  const query = '?start=' + dates[0] + '&end=' + dates[1]
  const [result, error, retry] = useLoad(
    () => Promise.all([api('performance' + query), api('orders?limit=6&sku=' + sku)]),
    [api, revision, query],
  )
  const [data, orders] = result || []
  return (
    <div className="stack">
      <div className="page-top">
        <div>
          {details && (
            <div className="overline">
              <span>{profile.name}</span>
              <span aria-hidden="true">·</span>
              <span className="mono">{sku}</span>
            </div>
          )}
          <h1>{details ? '经营复盘' : '经营总览'}</h1>
          <p>
            <span className="mono">{sku}</span> · {dates[0]} 至 {dates[1]}（柏林时间）
          </p>
        </div>
        <div className="actions">
          {details && <Weekly ctx={ctx} />}
          <Select
            aria-label="统计区间"
            value={period}
            onChange={(e) => {
              const n = Number(e.target.value)
              setPeriod(n)
              if (n) setDates([dayAgo(n - 1), berlin()])
            }}
          >
            <option value="1">今天</option>
            <option value="7">近 7 天</option>
            <option value="30">近 30 天</option>
            <option value="90">近 90 天</option>
            <option value="0">自定义</option>
          </Select>
          {details ? (
            <Button variant="outline" asChild>
              <a download href={'/api/performance/export' + query + '&sku=' + sku}>
                <FileDown />
                导出 CSV
              </a>
            </Button>
          ) : (
            canEdit && (
              <Button onClick={() => go('/orders?create=1')}>
                <Plus />
                录入订单
              </Button>
            )
          )}
        </div>
      </div>
      {!period && (
        <form
          className="range"
          onSubmit={(e) => {
            e.preventDefault()
            const f = e.currentTarget.elements
            setDates([f.from.value, f.to.value])
          }}
        >
          <Field title="开始日期">
            <Input name="from" type="date" defaultValue={dates[0]} max={berlin()} required />
          </Field>
          <Field title="结束日期">
            <Input name="to" type="date" defaultValue={dates[1]} max={berlin()} required />
          </Field>
          <Button type="submit">应用区间</Button>
        </form>
      )}
      {!details && !profile.revision && (
        <div className="onboard">
          <div>
            <div className="eyebrow">商品档案 · {sku}</div>
            <h2>完善{profile.name}的销售资料</h2>
            <p>录入售价、成本和商品依据，开始制作德语素材并核算订单贡献。</p>
            <Button onClick={() => go('/products')}>
              {ctx.isAdmin ? '完善商品资料' : '查看商品'} <ArrowRight />
            </Button>
          </div>
          <div>
            <CupArt duo />
          </div>
        </div>
      )}
      {!data ? (
        <Read error={error} onRetry={retry} rows={4} />
      ) : (
        <>
          <Cards data={data} />
          <div className="wide-grid">
            <Trend days={data.daily} />
            <Queue ctx={ctx} data={data} />
          </div>
          {details ? <Details ctx={ctx} data={data} /> : <OrderTable ctx={ctx} items={orders.items} />}
        </>
      )}
    </div>
  )
}
