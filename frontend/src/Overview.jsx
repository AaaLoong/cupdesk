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
  ChartLine,
  OctagonAlert,
  ArrowDown,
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

function Trend({ days }) {
  const [index, set] = useState(null)
  const [field, choose] = useState('net_cents')
  const shown = days.map((d) => d[field] / 100)
  const max = Math.max(...shown, 1)
  const step = 10 ** Math.floor(Math.log10(max))
  const cap = Math.ceil(max / step / 4) * 4 * step
  const x = (i) => (days.length === 1 ? 340 : 48 + (610 * i) / (days.length - 1))
  const y = (i) => 193 - (170 * shown[i]) / cap
  const path = shown.map((_, i) => (i ? 'L' : 'M') + x(i) + ' ' + y(i)).join(' ')
  const cols = [...new Set([0, 1, 2, 3, 4].map((i) => Math.round(((days.length - 1) * i) / 4)))]
  const hasData = days.some((d) => d.orders || d.spend_cents || d.clicks)
  return (
    <Panel
      title="经营趋势"
      sub="按柏林当地付款日归集"
      action={
        <Select aria-label="趋势指标" value={field} onChange={(e) => choose(e.target.value)}>
          <option value="net_cents">净销售额</option>
          <option value="spend_cents">广告消耗</option>
          <option value="refund_cents">退款金额</option>
        </Select>
      }
    >
      <div className="trend">
        {index != null && days[index] && (
          <span className="hover-readout">
            {days[index].day} · {money(days[index][field])}
          </span>
        )}
        <svg
          role="img"
          aria-label="所选日期内每日金额，单位欧元"
          viewBox="0 0 680 232"
          onPointerLeave={() => set(null)}
          onPointerMove={(e) => {
            const b = e.currentTarget.getBoundingClientRect()
            set(
              Math.max(
                0,
                Math.min(
                  days.length - 1,
                  Math.round(((((e.clientX - b.left) / b.width) * 680 - 48) / 610) * (days.length - 1)),
                ),
              ),
            )
          }}
        >
          <defs>
            <linearGradient id="fill" x1="0" y1="0" x2="0" y2="1">
              <stop stopColor="#10a37f" stopOpacity=".25" />
              <stop offset="100%" stopColor="#10a37f" stopOpacity=".01" />
            </linearGradient>
          </defs>
          {[0, 1, 2, 3, 4].map((i) => (
            <g key={i}>
              <path d={'M48 ' + (193 - i * 42.5) + ' h610'} stroke="var(--line)" strokeDasharray="4 5" />
              <text x="39" y={198 - i * 42.5} textAnchor="end">
                {hasData
                  ? new Intl.NumberFormat('en-US', { notation: 'compact' }).format((cap * i) / 4)
                  : i === 0
                    ? '0'
                    : ''}
              </text>
            </g>
          ))}
          {cols.map((i) => (
            <text key={i} x={x(i)} y="222" textAnchor="middle">
              {days[i].day.slice(5).replace('-', '/')}
            </text>
          ))}
          {hasData && (
            <>
              <path d={path + ' L' + x(days.length - 1) + ' 193 L' + x(0) + ' 193Z'} fill="url(#fill)" />
              <path d={path} stroke="#08846b" strokeWidth="3" strokeLinejoin="round" fill="none" />
              {shown.length < 32 &&
                shown.map((v, i) => (
                  <circle
                    key={i}
                    cx={x(i)}
                    cy={y(i)}
                    r="3.4"
                    fill="white"
                    stroke="#07846b"
                    strokeWidth="2"
                  />
                ))}
            </>
          )}
          {index != null && days[index] && (
            <g>
              <path d={'M' + x(index) + ' 18 V193'} stroke="#91afa5" strokeDasharray="3 3" />
              <circle cx={x(index)} cy={y(index)} r="6" fill="#09856a" stroke="white" strokeWidth="2" />
            </g>
          )}
        </svg>
        {!hasData && <span className="chart-empty">所选区间尚无订单或广告数据</span>}
      </div>
    </Panel>
  )
}

function Cards({ data }) {
  const a = data.summary,
    b = data.previous
  const cells = [
    ['净销售额', money(a.net_cents), 'net_cents', Wallet, '销售额扣除已登记退款'],
    [
      '付款订单',
      a.orders + ' 笔',
      'orders',
      ShoppingBag,
      a.units + ' 件 · 已退 ' + a.returned_units + ' 件',
    ],
    [
      '广告消耗',
      money(a.spend_cents),
      'spend_cents',
      Megaphone,
      a.clicks + ' 点击 · ' + a.impressions + ' 展示',
    ],
    [
      '净投产比',
      a.roas == null ? '—' : a.roas + '×',
      'roas',
      TrendingUp,
      '归因净额 ' + money(a.attributed_net_cents),
    ],
  ]
  return (
    <div className="kpis">
      {cells.map(([label, value, key, Icon, caption]) => {
        const delta = b[key] && a[key] != null ? ((a[key] - b[key]) / b[key]) * 100 : null
        return (
          <Card className="kpi" key={key}>
            <div>
              {label}
              <Icon size={17} />
            </div>
            <strong>{value}</strong>
            <p>
              {delta != null ? (
                <span className={delta === 0 ? '' : delta > 0 ? 'up' : 'down'}>
                  {delta > 0 ? <ArrowUpRight /> : <ArrowDownRight />}
                  {Math.abs(delta).toFixed(1)}% <small>较上期</small>
                </span>
              ) : (
                caption
              )}
            </p>
          </Card>
        )
      })}
    </div>
  )
}

function Queue({ ctx, data }) {
  const { go, state } = ctx
  const tasks = [
    [Package, '待发货订单', data.pending_ship, '/orders', '订单'],
    [
      MessagesSquare,
      '待人工答复',
      state.tickets.filter((t) => t.status === 'needs_human_review').length,
      '/support',
      '客服',
    ],
    [PackageCheck, '待处理售后', data.pending_returns, '/returns', '售后'],
    [
      TicketPercent,
      '待审批方案',
      state.plans.filter((t) => t.status === 'pending_review').length,
      '/ads',
      '审批',
    ],
  ]
  return (
    <Panel title="今日待办" sub="当前商品 · 全部未完成事项">
      <div className="todo">
        {tasks.map(([Icon, label, count, url]) => (
          <button key={url} onClick={() => go(url)}>
            <span className="chip">
              <Icon size={17} />
            </span>
            {label}
            <b>{count}</b>
            <ChevronRight size={15} />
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
      sub="整单金额 · 含当前商品"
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
              {['订单号', '付款日期', '顾客编号', '履约状态', '实收金额', ''].map((x) => (
                <TableHead key={x}>{x}</TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((o) => (
              <TableRow key={o.order_id}>
                <TableCell>
                  <button className="ref" onClick={() => go('/orders?id=' + o.order_id)}>
                    {o.order_id}
                  </button>
                </TableCell>
                <TableCell>{o.paid_at}</TableCell>
                <TableCell>{o.customer_ref || '—'}</TableCell>
                <TableCell>
                  <Status value={o.status} />
                </TableCell>
                <TableCell>
                  {o.status === 'cancelled' ? '—' : money(o.gross_cents - o.refund_cents)}
                </TableCell>
                <TableCell>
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
  return (
    <>
      <div className="wide-grid">
        <Panel title="净收入拆解" sub="所有金额以欧元计">
          {[
            ['付款销售额', money(m.gross_cents)],
            ['已完成退款', '− ' + money(m.refund_cents)],
            ['商品成本', money(m.cost_cents)],
            ['投放消耗', money(m.spend_cents)],
            ['扣除成本和广告后的估算贡献', money(m.margin_cents)],
          ].map(([k, v]) => (
            <p className="kv" key={k}>
              <span>{k}</span>
              <strong>{v}</strong>
            </p>
          ))}
          <p className="explain">
            {m.missing_cost_lines
              ? m.missing_cost_lines + ' 行下单时未登记成本，暂不计算贡献。'
              : '成本按下单快照与未退货数量估算。未计税费、运费和换货损耗。'}
          </p>
        </Panel>
        <Panel title="售后原因" sub={'按付款订单追溯 · 退款占比 ' + pct(m.refund_pct)}>
          {data.reasons.length ? (
            data.reasons.map((r) => (
              <p key={r.reason} className="kv">
                <span>
                  {reasons[r.reason]} · {r.cases} 件
                </span>
                <b>{money(r.refund_cents)}</b>
              </p>
            ))
          ) : (
            <Empty title="该区间没有售后申请" />
          )}
          <Arrow onClick={() => ctx.go('/returns')}>查看售后单</Arrow>
        </Panel>
      </div>
      <Panel title="推广来源" sub="只按订单行明确关联的方案归因，访客打开商品页不计广告点击。">
        {data.channels.length ? (
          <Table>
            <TableHeader>
              <TableRow>
                {[
                  '活动',
                  '浏览',
                  '点击 / 展示',
                  '点击率',
                  '订单',
                  '点击转化率',
                  '净销售额',
                  '消耗',
                  '净投产比',
                ].map((k) => (
                  <TableHead key={k}>{k}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.channels.map((c) => (
                <TableRow key={c.plan_id}>
                  <TableCell>
                    {c.plan_id ? (
                      <button className="ref" onClick={() => ctx.go('/ads?plan=' + c.plan_id)}>
                        {c.name}
                      </button>
                    ) : (
                      c.name
                    )}
                  </TableCell>
                  <TableCell>{c.views}</TableCell>
                  <TableCell>
                    {c.clicks} / {c.impressions}
                  </TableCell>
                  <TableCell>{pct(c.ctr_pct)}</TableCell>
                  <TableCell>{c.orders}</TableCell>
                  <TableCell>{pct(c.conversion_pct)}</TableCell>
                  <TableCell>{money(c.net_cents)}</TableCell>
                  <TableCell>{money(c.spend_cents)}</TableCell>
                  <TableCell>{c.roas == null ? '—' : c.roas + '×'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <Empty title="尚无推广来源记录" />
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
                {['订单号', '日期', '来源', '数量', '销售额', '退款', '净额'].map((n) => (
                  <TableHead key={n}>{n}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows
                .slice()
                .reverse()
                .map((r) => (
                  <TableRow key={r.order_id + '-' + r.line_id}>
                    <TableCell>
                      <button className="ref" onClick={() => ctx.go('/orders?id=' + r.order_id)}>
                        {r.order_id} · {r.line_id}
                      </button>
                    </TableCell>
                    <TableCell>{r.paid_at}</TableCell>
                    <TableCell>{r.plan_id || '未归因'}</TableCell>
                    <TableCell>{r.quantity}</TableCell>
                    <TableCell>{money(r.gross_cents)}</TableCell>
                    <TableCell>{money(r.refund_cents)}</TableCell>
                    <TableCell>{money(r.gross_cents - r.refund_cents)}</TableCell>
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
  const [result, error] = useLoad(
    () => Promise.all([api('performance' + query), api('orders?limit=6&sku=' + sku)]),
    [api, revision, query],
  )
  const [data, orders] = result || []
  return (
    <div className="stack">
      <div className="page-top">
        <div>
          {!details && <h1>经营总览</h1>}
          <p>
            {sku} · {dates[0]} 至 {dates[1]}
          </p>
        </div>
        <div className="actions">
          {details && <Weekly ctx={ctx} />}
          <Select
            aria-label="统计区间"
            value={period}
            onChange={(e) => {
              let n = Number(e.target.value)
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
          <Field title="开始">
            <Input name="from" type="date" defaultValue={dates[0]} max={berlin()} required />
          </Field>
          <Field title="结束">
            <Input name="to" type="date" defaultValue={dates[1]} max={berlin()} required />
          </Field>
          <Button>应用</Button>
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
        <Read error={error} />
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
