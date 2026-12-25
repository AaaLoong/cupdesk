import React, { useState, useEffect, useRef, useCallback, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import {
  LayoutDashboard,
  Boxes,
  MessagesSquare,
  ChartNoAxesCombined,
  ShoppingBag,
  Feather,
  Megaphone,
  PackageCheck,
  Settings,
  ChevronRight,
  RefreshCw,
  Menu,
  Sparkles,
  LogOut,
  CheckCircle,
  PanelLeft,
  ArrowUpRight,
  ArrowLeft,
  Plus,
  AlertCircle,
  X,
} from 'lucide-react'
import { Sheet, SheetContent, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { call, Button, Select, roles } from './shared'
import { Login, Logo, Offer, Reply } from './Public'
import './style.css'
import { setNonce } from 'get-nonce'
setNonce(document.querySelector('meta[name="cupdesk-style"]').content)

const Sales = lazy(() => import('./Orders').then((m) => ({ default: m.Orders })))
const Overview = lazy(() => import('./Overview'))
const Products = lazy(() => import('./Products'))
const Marketing = lazy(() => import('./Marketing'))
const ServiceDesk = lazy(() => import('./Support'))
const Assistant = lazy(() => import('./Assistant'))
const SettingsPage = lazy(() => import('./Settings'))

const nav = [
  ['/', LayoutDashboard, '经营总览', '经营概况'],
  ['/chat', Sparkles, '运营助手', '运营概况'],
  ['/products', Boxes, '商品资料', '店铺运营'],
  ['/content', Feather, '内容创作', '店铺运营'],
  ['/ads', Megaphone, '推广活动', '店铺运营'],
  ['/orders', ShoppingBag, '订单履约', '交易与服务'],
  ['/support', MessagesSquare, '客户服务', '交易与服务'],
  ['/returns', PackageCheck, '售后处理', '交易与服务'],
  ['/analytics', ChartNoAxesCombined, '经营复盘', '数据分析'],
  ['/settings', Settings, '团队设置', '账号'],
]
const titles = Object.fromEntries(nav.map(([p, i, t]) => [p, t]))
const loading = (
  <div className="loading-page">
    <Skeleton className="h-16 w-full" />
    <Skeleton className="h-44 w-full" />
    <Skeleton className="h-80 w-full" />
  </div>
)
function Workspace() {
  const [url, setUrl] = useState(new URL(location.href)),
    [sku, setSku] = useState(sessionStorage.getItem('cupdesk.sku') || 'CUP-450')
  const [snapshot, setSnapshot] = useState(null),
    [error, setError] = useState(''),
    [revision, setRevision] = useState(0)
  const [toast, setToast] = useState(null),
    [pending, setPending] = useState(false)
  const [open, setOpen] = useState(false),
    [small, setSmall] = useState(false)
  const seq = useRef(0),
    timer = useRef()
  const go = useCallback((path) => {
    history.pushState(null, '', path)
    setUrl(new URL(location.href))
    setOpen(false)
    window.scrollTo(0, 0)
  }, [])
  const notify = useCallback((text, isError = false) => {
    clearTimeout(timer.current)
    setToast({ text, isError })
    timer.current = setTimeout(() => setToast(null), 4800)
  }, [])
  const updateSku = useCallback(
    (value) => {
      sessionStorage.setItem('cupdesk.sku', value)
      setSku(value)
      setSnapshot(null)
      go(location.pathname)
    },
    [go],
  )
  const api = useCallback((path, body, key) => call(path, body, key, sku), [sku])
  const refresh = useCallback(async () => {
    const n = ++seq.current
    setPending(true)
    try {
      const user = await call('session')
      if (!user.products.some((x) => x.sku === sku)) {
        updateSku(user.products[0].sku)
        return
      }
      const [{ items: products }, state, { items: campaigns }] = await Promise.all([
        api('profiles'),
        api('state'),
        api('campaigns'),
      ])
      if (seq.current !== n) return
      setError('')
      setSnapshot({
        user,
        products,
        profile: products.find((i) => i.sku === sku),
        sku,
        state,
        campaigns,
      })
      setRevision((x) => x + 1)
    } catch (e) {
      if (seq.current === n) {
        setError(e.message)
        notify(e.message, true)
      }
    } finally {
      if (seq.current === n) setPending(false)
    }
  }, [api, sku, notify, updateSku])
  useEffect(() => {
    refresh()
  }, [refresh])
  useEffect(() => {
    const fn = () => setUrl(new URL(location.href))
    window.addEventListener('popstate', fn)
    return () => window.removeEventListener('popstate', fn)
  }, [])
  const path = url.pathname,
    title = titles[path] || '工作台'
  useEffect(() => {
    document.title = title + ' · Cupdesk'
  }, [title])
  if (!snapshot || snapshot.sku !== sku)
    return error ? (
      <section className="loading-page">
        <p>{error}</p>
        <Button onClick={refresh}>重试</Button>
      </section>
    ) : (
      loading
    )
  const { user, state, profile, products } = snapshot
  const ctx = {
    ...snapshot,
    api,
    go,
    refresh,
    notify,
    revision,
    params: url.searchParams,
    updateSku,
    canEdit: user.role !== 'reviewer',
    canReview: user.role !== 'operator',
    isAdmin: user.role === 'admin',
  }
  const count = {
    '/support': state.tickets.filter((t) => t.status === 'needs_human_review').length,
    '/ads': state.plans.filter((p) => p.status === 'pending_review').length,
  }
  const linkTo = (href, text, Icon) => (
    <a
      href={href}
      key={href}
      className="rail-item"
      aria-current={href === path ? 'page' : undefined}
      onClick={(e) => {
        if (!e.metaKey && !e.ctrlKey) {
          e.preventDefault()
          go(href)
        }
      }}
      title={text}
    >
      <Icon size={18} />
      <span>{text}</span>
      {count[href] > 0 && <strong>{count[href]}</strong>}
    </a>
  )
  const rail = (
    <>
      <Logo />
      <div className="store">
        <i className="flag" />
        <div>
          德国独立站<small>EUR · 柏林时间</small>
        </div>
      </div>
      <nav>
        {nav.slice(0, -1).map(([p, I, t, group], n) => (
          <React.Fragment key={p}>
            {n > 1 && group !== nav[n - 1][3] && <p>{group}</p>}
            {linkTo(p, t, I)}
          </React.Fragment>
        ))}
      </nav>
      <div className="rail-foot">
        {linkTo('/settings', '团队设置', Settings)}
        <div className="identity">
          <div className="avatar">{user.username[0].toUpperCase()}</div>
          <div>
            {user.username}
            <small>{roles[user.role]}</small>
          </div>
          <button
            aria-label="退出登录"
            title="退出登录"
            onClick={async () => {
              try {
                await api('logout', {})
                sessionStorage.removeItem('cupdesk.sku')
                location.replace('/login')
              } catch (e) {
                notify(e.message, true)
              }
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </div>
    </>
  )
  const screen = () => {
    switch (path) {
      case '/orders':
      case '/returns':
        return <Sales ctx={ctx} returns={path === '/returns'} />
      case '/content':
      case '/products':
        return <Products ctx={ctx} compose={path === '/content'} />
      case '/ads':
        return <Marketing ctx={ctx} />
      case '/support':
        return <ServiceDesk ctx={ctx} />
      case '/chat':
        return <Assistant ctx={ctx} />
      case '/settings':
        return <SettingsPage ctx={ctx} />
      case '/analytics':
      case '/reports':
        return <Overview ctx={ctx} details />
      default:
        return <Overview ctx={ctx} />
    }
  }
  const params = url.searchParams
  return (
    <div className={'shell ' + (small ? 'folded' : '')}>
      <aside className="rail">{rail}</aside>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side="left" className="drawer">
          <SheetTitle className="sr-only">菜单</SheetTitle>
          {rail}
        </SheetContent>
      </Sheet>
      <div className="desk">
        <header className="bar">
          <Button
            className="toggle"
            size="icon"
            variant="ghost"
            aria-label="收起导航"
            onClick={() => setSmall(!small)}
          >
            <PanelLeft />
          </Button>
          <Button
            className="hamburger"
            size="icon"
            variant="ghost"
            aria-label="打开菜单"
            onClick={() => setOpen(true)}
          >
            <Menu />
          </Button>
          <div className="crumb">
            <span>工作台</span>
            <ChevronRight size={14} />
            {title}
          </div>
          <div className="bar-right">
            <Select aria-label="切换商品" value={sku} onChange={(e) => updateSku(e.target.value)}>
              {products.map((p) => (
                <option key={p.sku} value={p.sku}>
                  {p.sku} · {p.name}
                </option>
              ))}
            </Select>
            <Button variant="ghost" size="icon" onClick={refresh} title="刷新数据" aria-label="刷新数据">
              <RefreshCw className={pending ? 'animate-spin' : ''} />
            </Button>
            <button className="avatar" aria-label="打开账号" onClick={() => go('/settings')}>
              {user.username[0].toUpperCase()}
            </button>
          </div>
        </header>
        <main className="body">
          {path !== '/' && path !== '/chat' && (
            <div className="page-top">
              <div>
                <div className="overline">
                  {profile.name} <span>·</span> {profile.sku}
                </div>
                <h1>{title}</h1>
              </div>
              {path === '/products' && ctx.isAdmin && (
                <Button onClick={() => go('/products?create=1')}>
                  <Plus />
                  新建商品
                </Button>
              )}
              {path === '/content' && (
                <Button variant="outline" onClick={() => go('/ads')}>
                  推广活动
                  <ArrowUpRight />
                </Button>
              )}
            </div>
          )}
          {error && <p className="error">{error}</p>}
          <Suspense fallback={loading}>
            <React.Fragment key={path + ':' + sku}>{screen()}</React.Fragment>
          </Suspense>
        </main>
      </div>
      {toast && (
        <div
          className={'toast ' + (toast.isError ? 'alert' : '')}
          role={toast.isError ? 'alert' : 'status'}
        >
          {toast.isError ? <AlertCircle /> : <CheckCircle />}
          {toast.text}
          <button aria-label="关闭提示" onClick={() => setToast(null)}>
            <X size={16} />
          </button>
        </div>
      )}
    </div>
  )
}
function App() {
  const path = location.pathname
  if (path === '/login') return <Login />
  if (path === '/reply') return <Reply />
  if (path.startsWith('/offer/')) return <Offer slug={path.slice(7)} />
  return <Workspace />
}
createRoot(document.getElementById('root')).render(<App />)
