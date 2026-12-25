import { useState } from 'react'
import { UserPlus, KeyRound, LogOut, Eye, EyeOff, Search, ShieldCheck } from 'lucide-react'
import {
  Panel,
  Button,
  Send,
  Field,
  Input,
  Select,
  Status,
  ConfirmModal,
  Empty,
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

function PasswordInput(props) {
  const [visible, setVisible] = useState(false)
  return (
    <div className="password-wrap">
      <Input {...props} type={visible ? 'text' : 'password'} />
      <button
        type="button"
        className="password-toggle"
        aria-label={visible ? '隐藏密码' : '显示密码'}
        onClick={() => setVisible((v) => !v)}
      >
        {visible ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  )
}

function Members({ ctx }) {
  const { revision, notify, api, user, refresh } = ctx
  const [busy, act] = useAct(notify)
  const [users, error, retryUsers] = useLoad(() => api('users'), [api, revision])
  const [confirmTarget, setConfirmTarget] = useState(null)

  function add(e) {
    e.preventDefault()
    const f = e.currentTarget,
      data = Object.fromEntries(new FormData(f))
    act(async () => {
      await api('users', data)
      f.reset()
      await refresh()
      notify('已添加成员 ' + data.username)
    })
  }

  function toggleStatus() {
    if (!confirmTarget) return
    const target = confirmTarget
    act(async () => {
      await api('users/' + target.username + '/status', { enabled: !target.enabled })
      setConfirmTarget(null)
      await refresh()
      notify('已' + (target.enabled ? '停用' : '启用') + '账号 ' + target.username)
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
          <Field title="初始密码" hint="至少 14 位字符">
            <PasswordInput
              name="password"
              autoComplete="new-password"
              required
              minLength={14}
              maxLength={128}
              placeholder="至少 14 位"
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
        <div className="member-list">
          <div className="member-row head">
            <span>成员账号</span>
            <span>角色与状态</span>
            <span>操作</span>
          </div>
          {users.items.map((r) => (
            <div className="member-row" key={r.username}>
              <strong className="mono">{r.username}</strong>
              <span className="actions">
                <span>{roles[r.role]}</span>
                <Status value={r.enabled ? 'enabled' : 'disabled'} />
              </span>
              {r.username === user.username ? (
                <small>当前账号</small>
              ) : (
                <Button
                  variant="outline"
                  disabled={busy}
                  size="sm"
                  onClick={() => setConfirmTarget(r)}
                >
                  {r.enabled ? '停用' : '启用'}
                </Button>
              )}
            </div>
          ))}
        </div>
      ) : (
        <Read error={error} onRetry={retryUsers} rows={3} />
      )}
      {confirmTarget && (
        <ConfirmModal
          danger={confirmTarget.enabled}
          title={(confirmTarget.enabled ? '停用' : '启用') + '成员账号「' + confirmTarget.username + '」？'}
          description={
            confirmTarget.enabled
              ? '停用后该成员的现有登录会话会立即失效，且无法登录工作台。'
              : '启用后该成员可恢复正常登录与操作权限。'
          }
          confirmLabel={confirmTarget.enabled ? '确认停用' : '确认启用'}
          busy={busy}
          onConfirm={toggleStatus}
          onClose={() => setConfirmTarget(null)}
        />
      )}
    </Panel>
  )
}

function Logs({ ctx, onCollapse }) {
  const [cursor, set] = useState([])
  const [q, setQ] = useState('')
  const [data, error, retry] = useLoad(
    () => ctx.api('audit' + (cursor.length ? '?before=' + cursor.at(-1) : '')),
    [ctx.api, ctx.revision, cursor],
  )
  const items = (data?.items || []).filter((i) => {
    const term = q.trim().toLowerCase()
    return !term || [i.actor, i.sku, i.method, i.path, i.status].join(' ').toLowerCase().includes(term)
  })

  return (
    <Panel
      title="操作记录"
      sub="时间为当前设备本地时间 · 最近 5 万条审计记录"
      action={
        <Button variant="outline" size="sm" onClick={onCollapse}>
          收起记录
        </Button>
      }
    >
      <div className="search-box">
        <Search size={15} aria-hidden="true" />
        <Input
          type="search"
          aria-label="筛选操作记录"
          placeholder="筛选当前页账号、商品、路径或状态码"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {data ? (
        !items.length ? (
          <Empty title={q ? '当前页无匹配记录' : '暂无操作记录'} />
        ) : (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>时间</TableHead>
                  <TableHead>账号</TableHead>
                  <TableHead>商品</TableHead>
                  <TableHead>操作路径</TableHead>
                  <TableHead className="num">结果</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {items.map((i) => {
                  const statusTone = i.status >= 500 ? 'red' : i.status >= 400 ? 'amber' : 'green'
                  return (
                    <TableRow key={i.id}>
                      <TableCell>{new Date(i.event_time * 1000).toLocaleString('zh-CN')}</TableCell>
                      <TableCell className="mono">{i.actor}</TableCell>
                      <TableCell className="mono">{i.sku}</TableCell>
                      <TableCell className="mono">{i.method + ' ' + i.path}</TableCell>
                      <TableCell className="num">
                        <span className={'status ' + statusTone}>{i.status}</span>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
            <div className="row">
              <small>第 {cursor.length + 1} 页 · 本页 {items.length} 条</small>
              <div className="actions">
                <Button
                  disabled={!cursor.length}
                  variant="outline"
                  size="sm"
                  onClick={() => set((xs) => xs.slice(0, -1))}
                >
                  上一页
                </Button>
                <Button
                  disabled={data.items.length < 100}
                  variant="outline"
                  size="sm"
                  onClick={() => set((xs) => [...xs, data.items.at(-1).id])}
                >
                  下一页
                </Button>
              </div>
            </div>
          </>
        )
      ) : (
        <Read error={error} onRetry={retry} rows={4} />
      )}
    </Panel>
  )
}

export default function Settings({ ctx }) {
  const [busy, act] = useAct(ctx.notify)
  const [logs, set] = useState(false)
  const [pwError, setPwError] = useState('')

  function submit(e) {
    e.preventDefault()
    const raw = Object.fromEntries(new FormData(e.currentTarget))
    if (raw.new_password !== raw.confirm_password) {
      setPwError('两次输入的新密码不一致，请重新核对。')
      return
    }
    setPwError('')
    act(async () => {
      await ctx.api('password', { password: raw.password, new_password: raw.new_password })
      location.replace('/login')
    })
  }

  return (
    <div className="stack">
      <div className="equal-grid">
        <Panel title={ctx.user.username} sub={roles[ctx.user.role] + ' · 变更密码将注销全部设备'}>
          <form className="form" onSubmit={submit}>
            <Field title="当前密码">
              <PasswordInput name="password" required autoComplete="current-password" />
            </Field>
            <Field title="新密码" hint="至少 14 个字符">
              <PasswordInput
                name="new_password"
                required
                autoComplete="new-password"
                minLength={14}
                maxLength={128}
                onChange={() => pwError && setPwError('')}
              />
            </Field>
            <Field title="确认新密码">
              <PasswordInput
                name="confirm_password"
                required
                autoComplete="new-password"
                minLength={14}
                maxLength={128}
                onChange={() => pwError && setPwError('')}
              />
            </Field>
            {pwError && (
              <p className="error" role="alert">
                {pwError}
              </p>
            )}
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
          <Logs ctx={ctx} onCollapse={() => set(false)} />
        ) : (
          <div>
            <Button variant="outline" onClick={() => set(true)}>
              <ShieldCheck />
              查看操作记录
            </Button>
          </div>
        ))}
    </div>
  )
}
