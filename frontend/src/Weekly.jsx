import { useState } from 'react'
import { CalendarRange } from 'lucide-react'
import { Button, Field, Input, Modal, Send, dayShift, pct, useAct } from './shared'

export default function Weekly({ ctx }) {
  const {
    state: { report: r },
    api,
    refresh,
    go,
    params,
    notify,
  } = ctx
  const [open, set] = useState(!!params.get('weekly'))
  const [start, setStart] = useState(r.weeks[0].start)
  const [busy, act] = useAct(notify)
  const close = () => {
    set(false)
    if (params.get('weekly')) go('/analytics')
  }
  const ranges = start
    ? [start + ' ~ ' + dayShift(start, 6), dayShift(start, 7) + ' ~ ' + dayShift(start, 13)]
    : ['前期', '本期']

  function submit(e) {
    e.preventDefault()
    const data = Object.fromEntries(new FormData(e.currentTarget))
    const pair = (i) => ({
      clicks: Number(data['clicks' + i]),
      attributed_orders: Number(data['orders' + i]),
    })
    act(async () => {
      await api('report', { start: data.start, previous: pair(0), current: pair(1) })
      await refresh()
      notify('已复算手工周报')
    })
  }
  const ppClass = r.cvr_pp == null || r.cvr_pp === 0 ? 'neutral' : r.cvr_pp > 0 ? 'up' : 'down'

  return (
    <>
      <Button variant="outline" onClick={() => set(true)}>
        <CalendarRange />
        手工周报
      </Button>
      {open && (
        <Modal
          title="独立周报对比"
          sub="此处按人工录入的归因窗口复算，不合并到真实订单与广告消耗。"
          close={close}
        >
          {!ctx.canEdit && (
            <p className="hint">当前为只读权限（审核员），仅可查阅已保存的周报对比数据。</p>
          )}
          <form className="form" onSubmit={submit}>
            <fieldset className="form" disabled={!ctx.canEdit}>
              <Field title="前期开始日期（周一）" hint="两周结束后需另留七天归因观察期。">
                <Input
                  type="date"
                  name="start"
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                  required
                />
              </Field>
              {r.weeks.map((w, i) => (
                <div key={i} className="factbox form">
                  <div className="row">
                    <b>{i ? '本期' : '前期'}</b>
                    <small className="mono">{ranges[i]}</small>
                  </div>
                  <div className="cols">
                    <Field title={(i ? '本期' : '前期') + '点击数'}>
                      <Input name={'clicks' + i} type="number" min={0} defaultValue={w.clicks} required />
                    </Field>
                    <Field title="归因订单">
                      <Input
                        name={'orders' + i}
                        type="number"
                        min={0}
                        defaultValue={w.attributed_orders}
                        required
                      />
                    </Field>
                  </div>
                </div>
              ))}
              <div className="factbox">
                <div className="row">
                  <b>
                    {r.source === 'example'
                      ? '示例数据'
                      : r.source === 'empty'
                        ? '未录入'
                        : '已保存数据'}
                  </b>
                  <span className={'delta-badge ' + ppClass}>
                    {r.cvr_pp == null
                      ? '缺少分母'
                      : (r.cvr_pp > 0 ? '+' : '') + r.cvr_pp + ' 个百分点'}
                  </span>
                </div>
                <p>
                  点击转化率：<strong>{pct(r.weeks[0].cvr)}</strong> →{' '}
                  <strong>{pct(r.weeks[1].cvr)}</strong>
                </p>
              </div>
            </fieldset>
            <div className="form-actions">
              <Button type="button" variant="outline" onClick={close}>
                关闭
              </Button>
              {ctx.canEdit && <Send busy={busy}>保存并复算</Send>}
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
