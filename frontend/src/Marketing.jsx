import { useEffect, useRef, useState } from 'react'
import {
  ExternalLink,
  Send as SendIcon,
  FileDown,
  ArrowRight,
  Receipt,
  Pause,
  Play,
  Square,
  Globe,
  ChevronRight,
  Plus,
  Search,
  X,
} from 'lucide-react'
import {
  Panel,
  Card,
  Field,
  Input,
  Button,
  Textarea,
  Send,
  Empty,
  Status,
  Select,
  Clipboard,
  ConfirmModal,
  Table,
  TableHead,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  channels,
  berlin,
  money,
  euros,
  cents,
  pct,
  dateTime,
  useAct,
} from './shared'

function CreatePlan({ ctx, onClose }) {
  const { state, params, notify, go, api, refresh, profile } = ctx
  const selected = state.copies.find((c) => c.copy_id === params.get('copy')) || state.copies[0]
  const [id, choose] = useState(selected?.copy_id),
    [busy, act] = useAct(notify)
  const source = state.copies.find((c) => c.copy_id === id) || selected
  const [budget, set] = useState(state.budget.daily_budget)
  const [requestKey, key] = useState(crypto.randomUUID())

  function submit(e) {
    e.preventDefault()
    act(async () => {
      const r = await api('plans', { copy_id: source.copy_id, daily_budget: Number(budget) }, requestKey)
      key(crypto.randomUUID())
      await refresh()
      onClose?.()
      go('/ads?plan=' + r.plan_id, { keepScroll: true })
      notify(r.status === 'blocked' ? '方案已拦截，未进入审批' : '方案已进入审核')
    })
  }

  return (
    <Panel
      title="新建推广方案"
      sub={'日预算上限 ' + money(profile.daily_limit * 100)}
      action={
        onClose && (
          <Button type="button" variant="ghost" size="icon" aria-label="收起新建表单" onClick={onClose}>
            <X size={16} />
          </Button>
        )
      }
    >
      {!selected ? (
        <Empty
          title="先制作推广素材"
          action={<Button onClick={() => go('/content')}>前往内容创作</Button>}
        />
      ) : (
        <form className="form" onSubmit={submit}>
          <Field title="素材版本">
            <Select
              name="copy_id"
              value={source.copy_id}
              onChange={(e) => {
                choose(e.target.value)
                key(crypto.randomUUID())
              }}
            >
              {state.copies.map((c) => (
                <option key={c.copy_id} value={c.copy_id}>
                  {c.copy_id} · {channels[c.channel] || '清洗校对'}
                </option>
              ))}
            </Select>
          </Field>
          <blockquote>{source.description_de}</blockquote>
          {!source.revision && (
            <p className="hint">校对稿只支持内部审核和导出。公开发布需要从商品档案生成带售价的素材。</p>
          )}
          {source.revision && source.revision !== profile.revision && (
            <p className="warn">资料版本已更新，此稿不能对外发布。</p>
          )}
          <Field title="日预算（€）">
            <Input
              type="number"
              name="daily_budget"
              required
              min="1"
              max="99999"
              step="1"
              value={budget}
              onChange={(e) => {
                set(e.target.value)
                key(crypto.randomUUID())
              }}
            />
          </Field>
          {Number(budget) > profile.daily_limit && (
            <p className="warn">
              超出上限 {money((Number(budget) - profile.daily_limit) * 100)}，本次只记录超限原因。
            </p>
          )}
          <Send busy={busy}>
            <SendIcon />
            提交方案
          </Send>
        </form>
      )}
    </Panel>
  )
}

function Publish({ ctx, plan }) {
  const { api, refresh, notify } = ctx
  const [busy, act] = useAct(notify)
  function save(e) {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget))
    act(async () => {
      await api('campaigns', { ...body, plan_id: plan.plan_id, ends_on: body.ends_on || null })
      await refresh()
      notify(ctx.user.demo ? '已生成本浏览器内的演示商品页' : '已生成可分享的商品页')
    })
  }
  return (
    <form className="form publish" onSubmit={save}>
      <h3>发布商品页</h3>
      <Field title="活动名称">
        <Input name="name" required minLength="2" maxLength="80" placeholder="例如 五月通勤系列" />
      </Field>
      <Field title="流量来源">
        <Select name="channel">
          {['search', 'newsletter', 'social', 'direct'].map((c) => (
            <option key={c} value={c}>
              {channels[c]}
            </option>
          ))}
        </Select>
      </Field>
      <div className="cols">
        <Field title="开始日期">
          <Input type="date" name="starts_on" defaultValue={berlin()} required />
        </Field>
        <Field title="截止日期（选填）">
          <Input type="date" name="ends_on" />
        </Field>
      </div>
      <p className="explain">
        {ctx.user.demo
          ? '仅在当前浏览器中预览商品页和体验顾客提问，不对外发布或扣费。'
          : '生效后，持链接的顾客可查看德语成稿和售价并提交咨询。渠道投放和付费仍需在外部平台完成。'}
      </p>
      <Send busy={busy}>
        <Globe />
        确认发布商品页
      </Send>
    </form>
  )
}

function Activity({ ctx, c }) {
  const { api, notify, refresh, canEdit } = ctx
  const [busy, act] = useAct(notify)
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [day, setDay] = useState(c.ends_on && c.ends_on < berlin() ? c.ends_on : berlin())
  const daily = c.daily.find((d) => d.day === day)
  const url = location.origin + '/offer/' + c.slug
  const path = 'campaigns/' + c.plan_id
  const formRef = useRef(null)

  const totalImpressions = c.daily.reduce((s, d) => s + d.impressions, 0)
  const totalClicks = c.daily.reduce((s, d) => s + d.clicks, 0)
  const totalSpend = c.daily.reduce((s, d) => s + d.spend_cents, 0)
  const ctr = totalImpressions > 0 ? Number(((totalClicks / totalImpressions) * 100).toFixed(1)) : null

  const change = (state) =>
    act(async () => {
      await api(path + '/status', { state })
      setConfirmEnd(false)
      await refresh()
      notify('活动状态已更新')
    })

  function save(e) {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    act(async () => {
      const r = await api(path + '/daily', {
        day,
        impressions: Number(data.impressions),
        clicks: Number(data.clicks),
        spend_cents: cents(data.spend),
        revision: daily?.revision || 0,
      })
      await refresh()
      notify(r.reason || '已更新经营报表')
    })
  }

  return (
    <div className="form publish">
      <div className="row">
        <div>
          <h3>{c.name}</h3>
          <small>
            {channels[c.channel]} · {c.starts_on} 至 {c.ends_on || '长期'}
          </small>
        </div>
        <Status value={c.status} />
      </div>

      <div className="sub-kpis">
        <div className="sub-kpi">
          <span>商品页浏览</span>
          <strong>{c.views}</strong>
        </div>
        <div className="sub-kpi">
          <span>累计点击 / 展示</span>
          <strong>
            {totalClicks} / {totalImpressions}
          </strong>
        </div>
        <div className="sub-kpi">
          <span>累计点击率</span>
          <strong>{pct(ctr)}</strong>
        </div>
        <div className="sub-kpi">
          <span>累计消耗</span>
          <strong>{money(totalSpend)}</strong>
          <small>日上限 {money(c.budget_cents)}</small>
        </div>
      </div>

      {c.reason && <p className="warn">{c.reason} 外部广告请在渠道方核实。</p>}

      <div className="actions">
        {c.status === 'active' && (
          <>
            <Button asChild variant="outline" size="sm">
              <a href={url} target="_blank" rel="noreferrer">
                查看商品页 <ExternalLink />
              </a>
            </Button>
            {!ctx.user.demo && <Clipboard label="复制推广链接" value={url} notify={notify} />}
          </>
        )}
        {canEdit && c.status !== 'ended' && (
          <>
            {c.state === 'paused' ? (
              <Button size="sm" disabled={busy} onClick={() => change('active')}>
                <Play />
                恢复
              </Button>
            ) : (
              <Button size="sm" variant="outline" disabled={busy} onClick={() => change('paused')}>
                <Pause />
                暂停
              </Button>
            )}
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirmEnd(true)}>
              <Square />
              结束
            </Button>
          </>
        )}
      </div>

      {canEdit && c.starts_on <= berlin() && (
        <form className="form factbox" onSubmit={save} ref={formRef}>
          <div className="row">
            <h3>登记渠道实绩</h3>
            <small>{daily ? '正在编辑 ' + day : '新增 ' + day + ' 数据'}</small>
          </div>
          <p className="explain">
            每天一行，重复保存会替换该日数字。今日超预算时自动暂停本站商品页，无法控制外部广告账户。
          </p>
          <Field title="数据日期">
            <Input
              type="date"
              name="day"
              value={day}
              onChange={(e) => setDay(e.target.value)}
              min={c.starts_on}
              max={c.ends_on && c.ends_on < berlin() ? c.ends_on : berlin()}
              required
            />
          </Field>
          <div className="trio" key={day + ':' + (daily?.revision || 0)}>
            {[
              ['展示', 'impressions'],
              ['点击', 'clicks'],
              ['消耗（€）', 'spend'],
            ].map(([label, k]) => (
              <Field title={label} key={k}>
                <Input
                  type="number"
                  min="0"
                  required
                  name={k}
                  step={k === 'spend' ? '.01' : '1'}
                  defaultValue={daily ? (k === 'spend' ? euros(daily.spend_cents) : daily[k]) : ''}
                />
              </Field>
            ))}
          </div>
          <Send busy={busy}>
            <Receipt />
            {daily ? '更新当日数据' : '登记消耗'}
          </Send>
        </form>
      )}

      {!!c.daily.length && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>日期</TableHead>
              <TableHead className="num">展示</TableHead>
              <TableHead className="num">点击</TableHead>
              <TableHead className="num">消耗</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {c.daily.map((d) => (
              <TableRow key={d.day} className={d.day === day ? 'row-selected' : ''}>
                <TableCell>
                  <button
                    type="button"
                    className="ref mono"
                    onClick={() => {
                      setDay(d.day)
                      formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
                    }}
                  >
                    {d.day}
                  </button>
                </TableCell>
                <TableCell className="num">{d.impressions}</TableCell>
                <TableCell className="num">{d.clicks}</TableCell>
                <TableCell className={'num ' + (d.spend_cents > c.budget_cents ? 'red-text' : '')}>
                  {money(d.spend_cents)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}

      <div className="actions">
        <Button variant="outline" onClick={() => ctx.go('/analytics')}>
          复盘来源与订单 <ArrowRight />
        </Button>
      </div>

      <details>
        <summary>操作历史（{c.history.length}）</summary>
        {c.history.map((r, i) => (
          <p className="kv" key={i}>
            <span>
              {dateTime(r.updated_at)} · {r.actor}
            </span>
            <b>
              {
                {
                  report: '登记消耗',
                  launch: '发布',
                  active: '恢复',
                  paused: '暂停',
                  ended: '结束',
                  budget_pause: '超限暂停',
                }[r.action]
              }
            </b>
          </p>
        ))}
      </details>

      {confirmEnd && (
        <ConfirmModal
          danger
          title="确认结束该推广活动？"
          description={'活动「' + c.name + '」结束后公开商品页将不可访问且无法恢复。'}
          confirmLabel="确认结束"
          busy={busy}
          onConfirm={() => change('ended')}
          onClose={() => setConfirmEnd(false)}
        />
      )}
    </div>
  )
}

function Detail({ ctx, plan }) {
  const { state, api, notify, go, refresh, campaigns, canEdit, canReview, profile, sku } = ctx
  const [busy, act] = useAct(notify)
  const [reviewError, setReviewError] = useState('')
  const noteRef = useRef(null)
  const copy = state.copies.find((c) => c.copy_id === plan.copy_id)
  const c = campaigns.find((c) => c.plan_id === plan.plan_id)

  function review(e) {
    e.preventDefault()
    const decision = e.nativeEvent.submitter.value,
      note = e.currentTarget.elements.note.value.trim()
    if (decision === 'rejected' && !note) {
      setReviewError('驳回需要注明原因，请先填写审核意见。')
      noteRef.current?.focus()
      return
    }
    setReviewError('')
    act(async () => {
      await api('plans/' + plan.plan_id + '/review', { decision, note })
      await refresh()
      notify('方案审核结果已保存')
    })
  }

  return (
    <Panel
      title={plan.plan_id}
      sub={dateTime(plan.created_at) + ' · ' + money(plan.daily_budget * 100) + '/日'}
      action={<Status value={c?.status || plan.status} />}
    >
      <div className="copy-preview" lang="de">
        <h3>{copy.title_de}</h3>
        <p>{copy.description_de}</p>
      </div>
      <div className="kv">
        <button type="button" className="ref mono" onClick={() => go('/content?id=' + copy.copy_id)}>
          {copy.copy_id}
        </button>
        <span>{copy.audience || plan.audience}</span>
      </div>
      {plan.reason && <p className="warn">{plan.reason}</p>}
      {plan.decision_note && <p className="hint">审核意见 · {plan.decision_note}</p>}
      {plan.status === 'pending_review' &&
        (plan.delivery !== 'ready' ? (
          canEdit && (
            <div>
              <Button
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    await api('plans/' + plan.plan_id + '/retry', {})
                    await refresh()
                  })
                }
              >
                重试审核通知
              </Button>
            </div>
          )
        ) : canReview ? (
          <form className="form" onSubmit={review}>
            <Field title="审核意见">
              <Textarea
                ref={noteRef}
                name="note"
                maxLength={500}
                placeholder="驳回时请说明原因"
                onChange={() => reviewError && setReviewError('')}
              />
            </Field>
            {reviewError && (
              <p className="error" role="alert">
                {reviewError}
              </p>
            )}
            <div className="actions">
              <Send busy={busy} value="approved">
                审核通过
              </Send>
              <Send busy={busy} variant="outline" value="rejected">
                驳回
              </Send>
            </div>
          </form>
        ) : (
          <p className="hint">等待审核员或管理员审批。</p>
        ))}
      {plan.status === 'approved' && (
        <>
          <div>
            <Button asChild variant="outline">
              <a download href={'/api/plans/' + plan.plan_id + '/export?sku=' + sku}>
                <FileDown />
                导出已审核方案
              </a>
            </Button>
          </div>
          {c ? (
            <Activity c={c} ctx={ctx} />
          ) : (
            canEdit &&
            (copy.revision === profile.revision ? (
              <Publish plan={plan} ctx={ctx} />
            ) : (
              <p className="hint">公开推广前请从当前商品档案重新制稿并审核。</p>
            ))
          )}
        </>
      )}
    </Panel>
  )
}

export default function Marketing({ ctx }) {
  const { state, params, go, campaigns } = ctx
  const copyParam = params.get('copy')
  const [filter, setFilter] = useState(params.get('filter') || '')
  const [query, setQuery] = useState('')
  const [showCreate, setShowCreate] = useState(() => Boolean(copyParam) || !state.plans.length)
  const detailRef = useRef(null)

  useEffect(() => {
    if (copyParam) setShowCreate(true)
  }, [copyParam])

  useEffect(() => {
    const f = params.get('filter') || ''
    if (f) setFilter(f)
  }, [params.get('filter')])

  const campaignMap = new Map(campaigns.map((c) => [c.plan_id, c]))
  const rows = state.plans.filter((p) => {
    const c = campaignMap.get(p.plan_id)
    const effective = c?.status || p.status
    const statusOk = !filter || p.status === filter || effective === filter
    const q = query.trim().toLowerCase()
    const queryOk = !q || [p.plan_id, p.copy_id, c?.name || ''].join(' ').toLowerCase().includes(q)
    return statusOk && queryOk
  })
  const plan = rows.find((p) => p.plan_id === (params.get('plan') || params.get('record'))) || rows[0]

  const pendingCount = state.plans.filter((p) => p.status === 'pending_review').length
  const liveCount = campaigns.filter((c) => c.status === 'active').length
  const totalSpend = campaigns.reduce(
    (sum, c) => sum + c.daily.reduce((s, d) => s + d.spend_cents, 0),
    0,
  )

  function selectPlan(planId) {
    go('/ads?plan=' + planId, { keepScroll: true })
    if (window.innerWidth <= 860) {
      requestAnimationFrame(() =>
        detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }),
      )
    }
  }

  return (
    <div className="stack">
      <div className="sub-kpis">
        <div className="sub-kpi">
          <span>全部方案</span>
          <strong>{state.plans.length}</strong>
        </div>
        <div className="sub-kpi">
          <span>待审批</span>
          <strong>{pendingCount}</strong>
        </div>
        <div className="sub-kpi">
          <span>投放中商品页</span>
          <strong>{liveCount}</strong>
        </div>
        <div className="sub-kpi">
          <span>已登记总消耗</span>
          <strong>{money(totalSpend)}</strong>
        </div>
      </div>

      <div className="work-grid">
        <div className="stack">
          {ctx.canEdit && showCreate && (
            <CreatePlan
              ctx={ctx}
              key={copyParam || 'create'}
              onClose={state.plans.length ? () => setShowCreate(false) : undefined}
            />
          )}
          <Panel
            title="方案记录"
            sub={rows.length + ' / ' + state.plans.length + ' 条'}
            action={
              ctx.canEdit && !showCreate ? (
                <Button size="sm" onClick={() => setShowCreate(true)}>
                  <Plus />
                  新建方案
                </Button>
              ) : null
            }
          >
            <div className="toolbar">
              <div className="search-box">
                <Search size={15} aria-hidden="true" />
                <Input
                  type="search"
                  aria-label="搜索推广方案"
                  placeholder="搜索方案号、活动名或素材号"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              <Select aria-label="筛选方案" value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="">全部状态</option>
                <option value="pending_review">待审批</option>
                <option value="approved">已通过</option>
                <option value="active">已发布</option>
                <option value="paused">已暂停</option>
                <option value="ended">已结束</option>
                <option value="rejected">已驳回</option>
                <option value="blocked">超预算</option>
              </Select>
            </div>
            <div className="list">
              {!rows.length ? (
                <Empty
                  title="暂无匹配方案"
                  action={
                    (filter || query) && (
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setFilter('')
                          setQuery('')
                        }}
                      >
                        重置筛选
                      </Button>
                    )
                  }
                />
              ) : (
                rows.map((p) => {
                  const c = campaignMap.get(p.plan_id)
                  const activeRow = p === plan
                  return (
                    <button
                      type="button"
                      aria-current={activeRow ? 'true' : undefined}
                      className={'list-row ' + (activeRow ? 'picked' : '')}
                      key={p.plan_id}
                      onClick={() => selectPlan(p.plan_id)}
                    >
                      <span>
                        <b>{c?.name || p.plan_id}</b>
                        <small>
                          <span className="mono">{c ? p.plan_id : p.copy_id}</span> ·{' '}
                          {money(p.daily_budget * 100)} / 日
                        </small>
                      </span>
                      <Status value={c?.status || p.status} />
                      <ChevronRight size={14} aria-hidden="true" />
                    </button>
                  )
                })
              )}
            </div>
          </Panel>
        </div>
        <div ref={detailRef}>
          {plan ? (
            <Detail ctx={ctx} plan={plan} key={plan.plan_id} />
          ) : (
            <Card className="panel">
              <Empty
                icon={Globe}
                title="审核与投放记录"
                sub="先创建方案，审核通过后可以发布独立推广页，并登记渠道数据。"
              />
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
