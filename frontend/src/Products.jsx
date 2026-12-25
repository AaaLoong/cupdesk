import { useRef, useState } from 'react'
import {
  BookOpen,
  Plus,
  ArrowRight,
  CircleCheck,
  Save,
  Trash2,
  FileCheck,
  Sparkles,
  History,
  PencilLine,
} from 'lucide-react'
import {
  Field,
  Input,
  Textarea,
  Button,
  Panel,
  Modal,
  ConfirmModal,
  Select,
  Empty,
  Status,
  Send,
  money,
  euros,
  cents,
  dateTime,
  channels,
  useAct,
  useLoad,
  Read,
  Clipboard,
} from './shared'
import { CupArt } from './Public'

const blankFact = () => ({
  _uid: crypto.randomUUID(),
  label: '',
  terms: '',
  answer_de: '',
  source: '',
})

function NewProduct({ ctx }) {
  const [busy, act] = useAct(ctx.notify)
  const [error, warning] = useState('')
  const close = () => ctx.go('/products', { keepScroll: true })
  function create(e) {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget))
    act(async () => {
      try {
        const p = await ctx.api('products', {
          ...body,
          sku: body.sku.toUpperCase(),
          confirm_care: true,
          capacity_ml: Number(body.capacity_ml),
          daily_limit: Number(body.daily_limit),
        })
        ctx.notify('商品已创建，请补充销售资料')
        ctx.updateSku(p.sku)
      } catch (e) {
        warning(e.message)
      }
    })
  }
  return (
    <Modal
      lockOutside
      title="新建商品"
      sub="先登记已核实的随行杯规格。SKU、容量与日预算上限创建后锁定。"
      close={close}
    >
      <form className="form" onSubmit={create}>
        <Field title="商品名称">
          <Input name="name" required maxLength="54" placeholder="例如 通勤随行杯" />
        </Field>
        <Field title="SKU" hint="3–32 位字母、数字、下划线和短横线">
          <Input name="sku" required placeholder="CUP-600" minLength={3} maxLength={32} />
        </Field>
        <div className="cols">
          <Field title="容量（ml）">
            <Input name="capacity_ml" type="number" min="1" max="20000" required />
          </Field>
          <Field title="日预算上限（€）">
            <Input name="daily_limit" type="number" min="1" max="99999" required />
          </Field>
        </div>
        <label className="check">
          <input type="checkbox" required />
          我已确认该商品的杯身可机洗、杯盖必须手洗。
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <Button type="button" variant="outline" disabled={busy} onClick={close}>
            取消
          </Button>
          <Send busy={busy}>新建并切换</Send>
        </div>
      </form>
    </Modal>
  )
}

function ProductForm({ ctx }) {
  const { profile: p, isAdmin, api, refresh, notify, go } = ctx
  const [list, change] = useState(() =>
    p.facts.map((f) => ({ ...f, _uid: f.id || crypto.randomUUID(), terms: f.terms.join('，') })),
  )
  const [dirty, setDirty] = useState(false)
  const [history, show] = useState(false)
  const [pendingBody, setPendingBody] = useState(null)
  const [busy, act] = useAct(notify)
  const [revs, error, retryRevs] = useLoad(() => api('profile/history'), [api, p.revision])
  const active = ctx.campaigns.some((c) => ['active', 'scheduled'].includes(c.status))

  function performSave(body) {
    act(async () => {
      const facts = list.map((f) => ({
        label: f.label.trim(),
        answer_de: f.answer_de.trim(),
        source: f.source.trim(),
        terms: f.terms
          .split(/[,，;；]/)
          .map((x) => x.trim())
          .filter(Boolean),
      }))
      const row = await api('profile', {
        ...body,
        revision: p.revision,
        price_cents: cents(body.price_cents),
        unit_cost_cents: cents(body.unit_cost_cents),
        facts,
      })
      setPendingBody(null)
      setDirty(false)
      await refresh()
      notify('已保存第 ' + row.revision + ' 版商品档案')
    })
  }

  function submit(e) {
    e.preventDefault()
    const body = Object.fromEntries(new FormData(e.currentTarget))
    if (active) {
      setPendingBody(body)
      return
    }
    performSave(body)
  }

  function edit(uid, k, v) {
    setDirty(true)
    change((old) => old.map((f) => (f._uid === uid ? { ...f, [k]: v } : f)))
  }

  return (
    <div className="work-grid">
      <div className="stack">
        <Panel
          title={p.name}
          sub={p.sku}
          action={<span className="pill mono">{p.revision ? 'v' + p.revision : '待补充'}</span>}
        >
          <div className="art-card">
            <CupArt />
            <span>商品示意</span>
          </div>
          {[
            ['容量', p.capacity_ml + ' ml'],
            ['杯身', '可机洗'],
            ['杯盖', '必须手洗'],
            ['预算上限', money(p.daily_limit * 100) + ' / 日'],
            ['已核实卖点', list.length + ' / 20 条'],
          ].map(([k, v]) => (
            <p className="kv" key={k}>
              <span>{k}</span>
              <b>{v}</b>
            </p>
          ))}
          <div className="actions">
            <Button variant="outline" onClick={() => show(true)}>
              <History />
              版本记录
            </Button>
            {p.revision > 0 && ctx.canEdit && (
              <Button onClick={() => go('/content')}>
                制作内容 <ArrowRight />
              </Button>
            )}
          </div>
        </Panel>
        {history && (
          <Modal
            title="商品档案版本"
            sub="最近 30 个版本。已提交审核的素材保留原始资料。"
            close={() => show(false)}
          >
            {!revs ? (
              <Read error={error} onRetry={retryRevs} rows={3} />
            ) : !revs.items.length ? (
              <Empty title="还没有保存记录" />
            ) : (
              revs.items.map((r) => (
                <details key={r.revision} className="history">
                  <summary>
                    <span className="mono">v{r.revision}</span> · {r.editor} · {dateTime(r.updated_at)}
                  </summary>
                  <p>
                    {r.name_de} · {money(r.price_cents)} / 成本 {money(r.unit_cost_cents)}
                  </p>
                  {r.facts.map((f) => (
                    <p key={f.id}>
                      {f.label} · {f.answer_de}（{f.source}）
                    </p>
                  ))}
                </details>
              ))
            )}
          </Modal>
        )}
      </div>
      <form className="stack" onSubmit={submit} onChange={() => setDirty(true)}>
        <Panel title="销售资料" sub="向顾客展示德语名称和售价。成本只用于内部经营核算。">
          <fieldset disabled={!isAdmin} className="form">
            <Field title="德语商品名">
              <Input
                required
                name="name_de"
                maxLength="90"
                minLength="2"
                defaultValue={p.name_de}
                placeholder="Beispiel Reisebecher"
              />
            </Field>
            <div className="cols">
              {[
                ['price_cents', '销售单价（€）'],
                ['unit_cost_cents', '单位成本（€）'],
              ].map(([k, v]) => (
                <Field key={k} title={v}>
                  <Input
                    required
                    type="number"
                    name={k}
                    defaultValue={euros(p[k])}
                    step="0.01"
                    min={k === 'price_cents' ? '0.01' : '0'}
                    max="1000000"
                    placeholder="0.00"
                  />
                </Field>
              ))}
            </div>
            <Field title="目标受众">
              <Input required name="audience" minLength="2" maxLength="100" defaultValue={p.audience} />
            </Field>
          </fieldset>
        </Panel>
        <Panel
          title="卖点与客服知识"
          sub={'用已核实的德语表述支持内容生成和客户问答（' + list.length + ' / 20 条）。来源仅团队可见。'}
          action={
            isAdmin && (
              <Button
                type="button"
                disabled={list.length >= 20}
                variant="outline"
                size="sm"
                onClick={() => {
                  setDirty(true)
                  change((xs) => [...xs, blankFact()])
                }}
              >
                <Plus />
                添加资料
              </Button>
            )
          }
        >
          {!list.length && (
            <Empty
              icon={BookOpen}
              title="仅有容量与清洗资料"
              sub="增加材料、保温时间、配件等经过核实的问答依据。"
            />
          )}
          {list.map((f, i) => (
            <fieldset disabled={!isAdmin} className="factbox form" key={f._uid}>
              <div className="row">
                <b>资料 {i + 1}</b>
                {isAdmin && (
                  <Button
                    variant="ghost"
                    type="button"
                    size="icon"
                    aria-label={'移除资料 ' + (i + 1)}
                    onClick={() => {
                      setDirty(true)
                      change((xs) => xs.filter((item) => item._uid !== f._uid))
                    }}
                  >
                    <Trash2 />
                  </Button>
                )}
              </div>
              <div className="cols">
                <Field title="主题">
                  <Input
                    required
                    minLength={2}
                    maxLength={44}
                    value={f.label}
                    onChange={(e) => edit(f._uid, 'label', e.target.value)}
                    placeholder="保温时长"
                  />
                </Field>
                <Field title="中德文关键词（逗号分隔）">
                  <Input
                    required
                    value={f.terms}
                    onChange={(e) => edit(f._uid, 'terms', e.target.value)}
                    placeholder="保温, warm, heiß"
                  />
                </Field>
              </div>
              <Field title="核准的德语表述">
                <Textarea
                  required
                  lang="de"
                  minLength={3}
                  maxLength={420}
                  value={f.answer_de}
                  onChange={(e) => edit(f._uid, 'answer_de', e.target.value)}
                  placeholder="仅填写有依据的表述"
                />
              </Field>
              <Field title="证据来源">
                <Input
                  required
                  minLength={2}
                  maxLength={140}
                  value={f.source}
                  onChange={(e) => edit(f._uid, 'source', e.target.value)}
                  placeholder="说明书页码、检测报告编号等"
                />
              </Field>
            </fieldset>
          ))}
          {active && <p className="warn">保存新版本会暂停当前商品的旧版推广页，历史订单和素材不会改变。</p>}
          {!isAdmin && <p className="muted">仅管理员可以更新商品档案。</p>}
        </Panel>
        {isAdmin && (
          <div className="sticky-save-bar">
            <span>
              {dirty ? '有未保存修改 · ' : ''}共 {list.length} / 20 条卖点知识
            </span>
            <Send busy={busy}>
              <Save />
              保存商品档案
            </Send>
          </div>
        )}
      </form>
      {pendingBody && (
        <ConfirmModal
          title="确认保存新版商品档案？"
          description="当前商品存在生效或排期中的公开推广页。保存新版本会暂停旧推广页，需使用新版本重新制稿并审核后发布。"
          confirmLabel="确认保存新版本"
          busy={busy}
          onConfirm={() => performSave(pendingBody)}
          onClose={() => setPendingBody(null)}
        />
      )}
    </div>
  )
}

function Creative({ ctx }) {
  const { profile: p, api, state, notify, canEdit, go, refresh, params } = ctx
  const [channel, choose] = useState('store'),
    [facts, check] = useState([]),
    [tone, setTone] = useState('standard')
  const [busy, act] = useAct(notify)
  const item = state.copies.find((c) => c.copy_id === params.get('id')) || state.copies[0]
  const [parent, setParent] = useState(null)
  const [original, setOriginal] = useState(state.original)
  const [mode, setMode] = useState(p.revision ? 'create' : 'correct')
  const formPanel = useRef(null)

  function generate(e) {
    e.preventDefault()
    act(async () => {
      const row =
        mode === 'create'
          ? await api('creatives', {
              channel,
              tone,
              revision: p.revision,
              parent_id: parent,
              fact_ids: facts,
            })
          : await api('copies', { original_de: original, tone })
      await refresh()
      setParent(null)
      go('/content?id=' + row.copy_id, { keepScroll: true })
      notify('已生成独立版本 ' + row.copy_id)
    })
  }

  function revise() {
    if (!item.brief) {
      setMode('correct')
      setOriginal(item.original_de)
      formPanel.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      return
    }
    setParent(item.copy_id)
    choose(item.channel)
    setTone(item.tone)
    check(item.brief.revision === p.revision ? item.brief.fact_ids : [])
    setMode('create')
    formPanel.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <div className="stack">
      <div className="equal-grid" ref={formPanel}>
        <Panel
          title="制作素材"
          sub={'商品依据 · ' + (p.revision ? '第 ' + p.revision + ' 版' : '初始清洗规范')}
        >
          <div className="segments" role="group" aria-label="创作模式">
            {[
              ['create', '按资料生成'],
              ['correct', '校对清洗文案'],
            ].map(([v, label]) => (
              <button
                type="button"
                key={v}
                aria-pressed={mode === v}
                onClick={() => setMode(v)}
              >
                {label}
              </button>
            ))}
          </div>
          {mode === 'create' && !p.revision ? (
            <Empty
              title="请先填写商品名称和售价"
              action={
                <Button variant="outline" onClick={() => go('/products')}>
                  前往商品资料
                </Button>
              }
            />
          ) : (
            <form className="form" onSubmit={generate}>
              <fieldset className="form" disabled={!canEdit}>
                {mode === 'create' ? (
                  <>
                    {parent && (
                      <div className="hint row">
                        <span>
                          正在基于 <span className="mono">{parent}</span> 另存新版本
                        </span>
                        <button type="button" className="ref" onClick={() => setParent(null)}>
                          取消关联
                        </button>
                      </div>
                    )}
                    <Field title="使用场景">
                      <Select value={channel} onChange={(e) => choose(e.target.value)}>
                        <option value="store">商品详情页</option>
                        <option value="search">搜索推广落地页</option>
                        <option value="email">邮件推广</option>
                      </Select>
                    </Field>
                    <div className="factbox">
                      <div className="row">
                        <b>选择已核实卖点</b>
                        <span className="pill">已选 {facts.length} / 6 条</span>
                      </div>
                      <p className="check">
                        <CircleCheck size={15} aria-hidden="true" />
                        {p.capacity_ml} ml · 杯身可机洗，杯盖须手洗（默认包含）
                      </p>
                      {p.facts.map((f) => (
                        <label className="check" key={f.id}>
                          <input
                            type="checkbox"
                            checked={facts.includes(f.id)}
                            disabled={facts.length >= 6 && !facts.includes(f.id)}
                            onChange={(e) =>
                              check(
                                e.target.checked ? [...facts, f.id] : facts.filter((x) => x !== f.id),
                              )
                            }
                          />
                          <span>{f.label}</span>
                          <small>{f.source}</small>
                        </label>
                      ))}
                      {facts.length >= 6 && (
                        <small>已达单稿 6 条卖点上限，取消勾选任意项后可更换。</small>
                      )}
                    </div>
                  </>
                ) : (
                  <Field title="现有德语说明">
                    <Textarea
                      required
                      minLength={2}
                      maxLength={800}
                      rows={5}
                      value={original}
                      onChange={(e) => setOriginal(e.target.value)}
                    />
                  </Field>
                )}
                <Field title="清洗说明风格">
                  <Select value={tone} onChange={(e) => setTone(e.target.value)}>
                    <option value="standard">标准说明</option>
                    <option value="compact">精简短句</option>
                  </Select>
                </Field>
                {!canEdit && <p className="muted">审核员仅可查阅与复制已生成的素材版本。</p>}
                <Send busy={busy}>
                  <Sparkles />
                  {mode === 'create' ? '生成素材版本' : '生成候选稿'}
                </Send>
              </fieldset>
            </form>
          )}
        </Panel>
        <Panel title="德语成稿" sub={item?.copy_id} action={item && <Status value={item.status} />}>
          {!item ? (
            <Empty
              icon={FileCheck}
              title="生成后在这里预览"
              sub="每次保存都会保留独立的正文、价格与来源。"
            />
          ) : (
            <>
              <div className="copy-preview" lang="de">
                <h2>{item.title_de}</h2>
                <p>{item.description_de}</p>
                {item.price_cents && <b>{money(item.price_cents)}</b>}
              </div>
              <p className="explain">{item.reason}</p>
              {item.evidence?.map((f) => (
                <p key={f.id} className="kv">
                  <b>{f.label}</b>
                  <span>{f.source}</span>
                </p>
              ))}
              <div className="actions">
                <Clipboard value={item.title_de + '\n' + item.description_de} notify={notify} />
                {canEdit && (
                  <>
                    <Button variant="outline" onClick={revise}>
                      <PencilLine />
                      另存版本
                    </Button>
                    <Button onClick={() => go('/ads?copy=' + item.copy_id)}>
                      用于推广
                      <ArrowRight />
                    </Button>
                  </>
                )}
              </div>
            </>
          )}
        </Panel>
      </div>
      <Panel title="素材版本" sub={state.copies.length + ' 条记录'}>
        {!state.copies.length ? (
          <Empty title="暂未制作素材" />
        ) : (
          <div className="list">
            {state.copies.map((c) => {
              const activeRow = item?.copy_id === c.copy_id
              return (
                <button
                  type="button"
                  key={c.copy_id}
                  aria-current={activeRow ? 'true' : undefined}
                  className={'list-row ' + (activeRow ? 'picked' : '')}
                  onClick={() => go('/content?id=' + c.copy_id, { keepScroll: true })}
                >
                  <span>
                    <b>{c.title_de}</b>
                    <small>
                      <span className="mono">{c.copy_id}</span> · {channels[c.channel] || '清洗校对'}
                      {c.brief?.parent_id ? ' · 基于 ' + c.brief.parent_id : ''}
                    </small>
                  </span>
                  <small>{dateTime(c.created_at)}</small>
                  <ArrowRight size={16} aria-hidden="true" />
                </button>
              )
            })}
          </div>
        )}
      </Panel>
    </div>
  )
}

export default function Products({ ctx, compose }) {
  if (compose) return <Creative ctx={ctx} />
  return (
    <>
      {ctx.isAdmin && ctx.params.get('create') && <NewProduct ctx={ctx} />}
      <ProductForm key={ctx.profile.revision} ctx={ctx} />
    </>
  )
}
