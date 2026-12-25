import { useEffect, useState, useRef } from 'react'
import { ArrowUpRight, LoaderCircle, Inbox, ChevronDown, Check, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogHeader,
  DialogDescription,
} from '@/components/ui/dialog'
import { Table, TableHeader, TableHead, TableBody, TableRow, TableCell } from '@/components/ui/table'
export {
  Button,
  Card,
  Badge,
  Input,
  Textarea,
  Skeleton,
  Table,
  TableHeader,
  TableBody,
  TableHead,
  TableRow,
  TableCell,
}

const formatter = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' })
export const money = (n) => (n == null || Number.isNaN(n) ? '—' : formatter.format(n / 100))
export const euros = (n) => (n == null || Number.isNaN(n) ? '' : (n / 100).toFixed(2))
export const cents = (n) => {
  const num = Number(n)
  return Number.isFinite(num) ? Math.round(num * 100) : 0
}
export const pct = (n) => (n == null ? '—' : n + '%')
export const dateTime = (t) =>
  t
    ? new Date(t).toLocaleString('zh-CN', {
        timeZone: 'Europe/Berlin',
        hour12: false,
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
    : '—'
export const fullDateTime = (t) =>
  t
    ? new Date(t).toLocaleString('zh-CN', {
        timeZone: 'Europe/Berlin',
        hour12: false,
        dateStyle: 'short',
        timeStyle: 'short',
      })
    : '—'
export const berlin = () =>
  new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Berlin' }).format(new Date())
export const dayAgo = (days, end = berlin()) =>
  new Date(Date.parse(end) - days * 86400000).toISOString().slice(0, 10)
export const dayShift = (start, days) =>
  new Date(Date.parse(start) + days * 86400000).toISOString().slice(0, 10)
export const roles = { admin: '管理员', reviewer: '审核员', operator: '运营' }
export const channels = {
  search: '搜索广告',
  newsletter: '邮件',
  direct: '站内',
  social: '社交媒体',
  store: '商品详情',
  email: '邮件',
}
const labels = {
  completed: '已完成',
  scheduled: '未开始',
  ended: '已结束',
  active: '已发布',
  paused: '已暂停',
  paid: '待发货',
  pending: '待审核',
  shipped: '运输中',
  partial: '部分发货',
  cancelled: '已取消',
  delivered: '已签收',
  candidate: '候选稿',
  resolved: '已处理',
  draft: '答复草稿',
  needs_human_review: '待人工',
  pending_review: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  blocked: '超预算',
  report: '已计算',
  error: '失败',
  skipped: '已跳过',
  info: '已查询',
  clarify: '待补充',
  enabled: '正常',
  disabled: '已停用',
}
const returnLabels = {
  pending: '待审核',
  approved: '待处理',
  rejected: '已驳回',
  completed: '已完成',
}

export function Status({ value, context }) {
  const isReturn = context === 'return'
  const text = (isReturn && returnLabels[value]) || labels[value] || value
  const type =
    isReturn && value === 'approved'
      ? 'blue'
      : ['approved', 'resolved', 'active', 'delivered', 'completed', 'report', 'enabled'].includes(value)
        ? 'green'
        : ['shipped'].includes(value)
          ? 'blue'
          : ['blocked', 'rejected', 'error'].includes(value)
            ? 'red'
            : [
                  'needs_human_review',
                  'pending_review',
                  'pending',
                  'paid',
                  'partial',
                  'paused',
                  'clarify',
                ].includes(value)
              ? 'amber'
              : 'slate'
  return (
    <Badge variant="secondary" className={'status ' + type}>
      <i aria-hidden="true" />
      {text}
    </Badge>
  )
}

export function Field({ title, children, hint }) {
  return (
    <label className="field">
      <span className="field-label">{title}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}

export function Select({ children, className = '', ...p }) {
  return (
    <span className={'select ' + className}>
      <select {...p}>{children}</select>
      <ChevronDown size={14} aria-hidden="true" />
    </span>
  )
}

export function Panel({ title, action, children, sub, className = '' }) {
  return (
    <Card className={'panel ' + className}>
      <header>
        <div>
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </header>
      {children}
    </Card>
  )
}

export function Modal({ title, sub, close, wide = false, lockOutside = false, children }) {
  return (
    <Dialog open onOpenChange={(v) => !v && close()}>
      <DialogContent
        className={'modal ' + (wide ? 'modal-wide' : '')}
        onPointerDownOutside={lockOutside ? (e) => e.preventDefault() : undefined}
      >
        <DialogHeader className="modal-head">
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{sub || ' '}</DialogDescription>
        </DialogHeader>
        <div className="modal-body">{children}</div>
      </DialogContent>
    </Dialog>
  )
}

export function ConfirmModal({
  title,
  description,
  confirmLabel = '确认',
  cancelLabel = '取消',
  danger = false,
  busy = false,
  onConfirm,
  onClose,
}) {
  return (
    <Modal title={title} sub={description} close={onClose}>
      <div className="form-actions">
        <Button type="button" variant="outline" disabled={busy} onClick={onClose}>
          {cancelLabel}
        </Button>
        <Button
          type="button"
          variant={danger ? 'destructive' : 'default'}
          disabled={busy}
          onClick={onConfirm}
        >
          {busy && <LoaderCircle className="animate-spin" />}
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  )
}

export function Empty({ title, sub, action, icon: Icon = Inbox }) {
  return (
    <div className="blank">
      <span className="blank-icon" aria-hidden="true">
        <Icon size={24} />
      </span>
      <strong>{title}</strong>
      {sub && <p>{sub}</p>}
      {action}
    </div>
  )
}

export function Arrow({ children, onClick }) {
  return (
    <Button type="button" variant="link" size="sm" onClick={onClick}>
      {children}
      <ArrowUpRight />
    </Button>
  )
}

export function Send({ children, busy, ...props }) {
  return (
    <Button type="submit" disabled={busy} {...props}>
      {busy ? <LoaderCircle className="animate-spin" /> : null}
      {children}
    </Button>
  )
}

export function useAct(notify) {
  const guard = useRef(false)
  const [busy, setBusy] = useState(false)
  const act = async (fn) => {
    if (guard.current) return
    guard.current = true
    setBusy(true)
    try {
      return await fn()
    } catch (e) {
      notify(e.message, true)
    } finally {
      setBusy(false)
      guard.current = false
    }
  }
  return [busy, act]
}

export function useLoad(fetcher, deps) {
  const [value, setValue] = useState(null),
    [error, setError] = useState(''),
    [tick, setTick] = useState(0)
  const retry = () => setTick((n) => n + 1)
  useEffect(() => {
    let valid = true
    setError('')
    setValue(null)
    fetcher()
      .then((v) => {
        if (valid) setValue(v)
      })
      .catch((e) => {
        if (valid) setError(e.message)
      })
    return () => {
      valid = false
    }
  }, [...deps, tick])
  return [value, error, retry]
}

export function Read({ data, error, onRetry, rows = 3 }) {
  if (error) {
    return (
      <div className="error-box" role="alert">
        <p>{error}</p>
        {onRetry && (
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw size={14} />
            重试
          </Button>
        )}
      </div>
    )
  }
  if (!data) {
    return (
      <div className="skeleton-stack" role="status" aria-label="正在读取记录">
        <span className="sr-only">正在读取记录…</span>
        {Array.from({ length: rows }).map((_, i) => (
          <Skeleton key={i} className={i === 0 ? 'h-12 w-full' : 'h-9 w-full'} />
        ))}
      </div>
    )
  }
  return null
}

export function Clipboard({ value, label = '复制', notify }) {
  const [ok, set] = useState(false)
  return (
    <Button
      type="button"
      size="sm"
      variant="outline"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          set(true)
          setTimeout(() => set(false), 1400)
        } catch {
          notify('请手动选择文本复制。', true)
        }
      }}
    >
      {ok ? (
        <>
          <Check />
          已复制
        </>
      ) : (
        label
      )}
    </Button>
  )
}

export async function call(path, body, key, sku) {
  const headers = {}
  if (sku) headers['X-Cupdesk-SKU'] = sku
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    headers['Idempotency-Key'] = key || crypto.randomUUID()
  }
  const r = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
    headers,
  })
  if (r.status === 401 && path !== 'login') {
    location.replace('/login')
    throw Error('登录已失效')
  }
  const data = await r.json().catch(() => null)
  if (!r.ok || !data) throw Error(data?.error || '请求未完成，请稍后再试。')
  return data
}
