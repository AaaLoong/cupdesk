import { useState } from 'react'
import { UserPlus, KeyRound, LogOut } from 'lucide-react'
import {
  Panel,
  Button,
  Send,
  Field,
  Input,
  Select,
  roles,
  useLoad,
  useAct,
  Read,
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from './shared'
function Members({ ctx }) {
  const { revision, notify, api, user, refresh } = ctx
  const [busy, act] = useAct(notify)
  const [users, error] = useLoad(() => api('users'), [api, revision])
  function add(e) {
    e.preventDefault()
    const f = e.currentTarget,
      data = Object.fromEntries(new FormData(f))
    act(async () => {
      await api('users', data)
      f.reset()
      await refresh()
      notify('已添加成员')
    })
  }
  return (
    <Panel
      title="成员与权限"
      sub="运营提交并办理，审核员负责审批，管理员维护商品与账号。所有成员可查看团队业务数据。"
    >
      <form className="form" onSubmit={add}>
        <div className="cols">
          <Field title="新成员账号">
            <Input
              name="username"
              autoComplete="off"
              maxLength={40}
              minLength={3}
              required
              placeholder="英文、数字、点或短横线"
            />
          </Field>
          <Field title="初始密码">
            <Input
              name="password"
              autoComplete="new-password"
              required
              minLength={14}
              type="password"
              maxLength={128}
            />
          </Field>
        </div>
        <div className="row">
          <Select name="role" aria-label="角色" defaultValue="operator">
            {Object.entries(roles).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </Select>
          <Send busy={busy}>
            <UserPlus />
            添加成员
          </Send>
        </div>
      </form>
      {users ? (
        users.items.map((r) => (
          <div className="kv" key={r.username}>
            <strong>{r.username}</strong>
            <span>
              {roles[r.role]} · {r.enabled ? '正常' : '已停用'}
            </span>
            {r.username === user.username ? (
              <small>当前账号</small>
            ) : (
              <Button
                variant="outline"
                disabled={busy}
                size="sm"
                onClick={() =>
                  act(async () => {
                    await api('users/' + r.username + '/status', { enabled: !r.enabled })
                    await refresh()
                  })
                }
              >
                {r.enabled ? '停用' : '启用'}
              </Button>
            )}
          </div>
        ))
      ) : (
        <Read error={error} />
      )}
    </Panel>
  )
}
function Logs({ ctx }) {
  const [cursor, set] = useState([])
  const [data, error] = useLoad(
    () => ctx.api('audit' + (cursor.length ? '?before=' + cursor.at(-1) : '')),
    [ctx.api, ctx.revision, cursor],
  )
  return (
    <Panel title="操作记录" sub="时间为当前设备本地时间">
      {data ? (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                {['时间', '账号', '商品', '操作路径', '结果'].map((x) => (
                  <TableHead key={x}>{x}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((i) => (
                <TableRow key={i.id}>
                  <TableCell>{new Date(i.event_time * 1000).toLocaleString('zh-CN')}</TableCell>
                  <TableCell>{i.actor}</TableCell>
                  <TableCell>{i.sku}</TableCell>
                  <TableCell>{i.method + ' ' + i.path}</TableCell>
                  <TableCell>{i.status}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="row">
            <Button
              disabled={!cursor.length}
              variant="outline"
              onClick={() => set((xs) => xs.slice(0, -1))}
            >
              上一页
            </Button>
            <Button
              disabled={data.items.length < 100}
              variant="outline"
              onClick={() => set((xs) => [...xs, data.items.at(-1).id])}
            >
              下一页
            </Button>
          </div>
        </>
      ) : (
        <Read error={error} />
      )}
    </Panel>
  )
}
export default function Settings({ ctx }) {
  const [busy, act] = useAct(ctx.notify)
  const [logs, set] = useState(false)
  function submit(e) {
    e.preventDefault()
    const params = Object.fromEntries(new FormData(e.currentTarget))
    act(async () => {
      await ctx.api('password', params)
      location.replace('/login')
    })
  }
  return (
    <div className="stack">
      <div className="equal-grid">
        <Panel title={ctx.user.username} sub={roles[ctx.user.role] + ' · 变更密码将注销全部设备'}>
          <form className="form" onSubmit={submit}>
            <Field title="当前密码">
              <Input type="password" name="password" required autoComplete="current-password" />
            </Field>
            <Field title="新密码" hint="至少 14 个字符">
              <Input
                name="new_password"
                type="password"
                required
                autoComplete="new-password"
                minLength={14}
                maxLength={128}
              />
            </Field>
            <div className="actions">
              <Send busy={busy}>
                <KeyRound />
                修改密码
              </Send>
              <Button
                variant="outline"
                type="button"
                onClick={() =>
                  act(async () => {
                    await ctx.api('logout', {})
                    location.replace('/login')
                  })
                }
              >
                <LogOut />
                退出登录
              </Button>
            </div>
          </form>
        </Panel>
        {ctx.isAdmin && <Members ctx={ctx} />}
      </div>
      {ctx.isAdmin &&
        (logs ? (
          <Logs ctx={ctx} />
        ) : (
          <Button variant="outline" onClick={() => set(true)}>
            查看操作记录
          </Button>
        ))}
    </div>
  )
}
