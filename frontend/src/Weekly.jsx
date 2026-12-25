import { useState } from 'react'
import { Button, Field, Input, Modal, Send, pct, useAct } from './shared'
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
  const [busy, act] = useAct(notify)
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
  return (
    <>
      <Button variant="outline" onClick={() => set(true)}>
        手工周报
      </Button>
      {open && (
        <Modal
          title="独立周报对比"
          sub="此处按人工录入的归因窗口复算，不合并到真实订单与广告消耗。"
          close={() => {
            set(false)
            if (params.get('weekly')) go('/analytics')
          }}
        >
          <form className="form" onSubmit={submit}>
            <fieldset className="form" disabled={!ctx.canEdit}>
              <Field title="前期开始日期（周一）" hint="两周结束后需另留七天归因观察期。">
                <Input type="date" name="start" defaultValue={r.weeks[0].start} required />
              </Field>
              {r.weeks.map((w, i) => (
                <div key={i} className="cols">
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
              ))}
              <div className="factbox">
                <b>
                  {r.source === 'example' ? '示例数据' : r.source === 'empty' ? '未录入' : '已保存数据'}
                </b>
                <p>
                  转化率 {pct(r.weeks[0].cvr)} → {pct(r.weeks[1].cvr)} ·{' '}
                  {r.cvr_pp == null ? '缺少分母' : r.cvr_pp + ' 个百分点'}
                </p>
              </div>
              <Send busy={busy}>保存并复算</Send>
            </fieldset>
          </form>
        </Modal>
      )}
    </>
  )
}
