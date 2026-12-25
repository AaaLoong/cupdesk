import { useState, useRef } from 'react'
import {
  ArrowRight,
  CheckCircle2,
  ArrowUpRight,
  LockKeyhole,
  ReceiptText,
  RefreshCcw,
  Eye,
  EyeOff,
} from 'lucide-react'
import { Button, Field, Input, Send, Skeleton, Textarea, call, money, useLoad } from './shared'

export function Logo() {
  return (
    <div className="logo">
      <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
        <rect width="36" height="36" rx="10" fill="currentColor" />
        <path
          d="M9 12H27 M11 16L13 26H23L25 16 M14 8H22"
          stroke="white"
          strokeWidth="2.7"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      Cupdesk
    </div>
  )
}

export function CupArt({ duo = false }) {
  const uid = duo ? 'two' : 'one'
  const paint = (n) => 'url(#' + uid + n + ')'
  const vessel = (name, body, cap) => (
    <g id={uid + name}>
      <defs>
        <linearGradient id={uid + body[0].slice(1)}>
          {body.map((c, i) => (
            <stop key={i} offset={i / (body.length - 1)} stopColor={c} />
          ))}
        </linearGradient>
        <linearGradient id={uid + cap[0].slice(1)}>
          {cap.map((c, i) => (
            <stop key={i} offset={i / (cap.length - 1)} stopColor={c} />
          ))}
        </linearGradient>
      </defs>
      <path
        d="M-82 -93L-64 151 Q-63 162 -52 166 Q0 179 52 166 Q63 162 64 151 L82 -93Z"
        fill={paint(body[0].slice(1))}
      />
      <path
        d="M-64 150Q0 170 64 150M-81 -73Q0 -53 81 -73"
        fill="none"
        stroke="#101f16"
        strokeOpacity=".22"
        strokeWidth="3"
      />
      <path d="M-82 -99V-75Q0 -55 82 -75V-99Z" fill={paint('steel')} />
      <path
        d="M-87 -132L-85 -96Q-84 -87 -79 -87Q0 -68 79 -87Q84 -87 85 -96L87 -132Z"
        fill={paint(cap[0].slice(1))}
      />
      <ellipse cy="-132" rx="87" ry="18" fill={cap[3]} />
      <ellipse cy="-133" rx="77" ry="13" fill={cap[0]} />
      <path d="M-58 -132L-44 -144Q-42 -147 -34 -147H-10L-6 -135L-10 -129H-54Z" fill={cap[2]} />
      <path d="M-85 -117Q0 -94 85 -117" fill="none" stroke="#fff" strokeOpacity=".25" />
      <path
        d="M-14 30H14M-10 37L-7 53H7L10 37M-6 23H6"
        stroke={name === 'teal' ? '#f6f0d6' : '#354837'}
        fill="none"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </g>
  )
  return (
    <svg className="cup-art" viewBox="0 0 620 470" aria-hidden="true">
      <defs>
        <linearGradient id={uid + 'steel'}>
          <stop stopColor="#68736e" />
          <stop offset=".26" stopColor="#eef1ed" />
          <stop offset=".64" stopColor="#9ca6a0" />
          <stop offset=".88" stopColor="#d9dcd5" />
          <stop offset="1" stopColor="#57665c" />
        </linearGradient>
        <filter id={uid + 'blur'} x="-60%" width="220%" y="-200%" height="500%">
          <feGaussianBlur stdDeviation="12" />
        </filter>
        {vessel(
          'teal',
          ['#153b35', '#276453', '#438270', '#296859', '#134539', '#0a2925'],
          ['#0b2823', '#18443b', '#246650', '#347764', '#143e35'],
        )}
        {vessel(
          'sand',
          ['#b4a893', '#ebdfc6', '#fff5df', '#eadfc7', '#d1c5af', '#b2a78e'],
          ['#978f7a', '#d4c9ad', '#ece1c5', '#fff3d8', '#aea38c'],
        )}
      </defs>
      <ellipse
        cx="295"
        cy="410"
        rx={duo ? 198 : 106}
        ry="19"
        fill="#092e21"
        opacity=".36"
        filter={paint('blur')}
      />
      {duo && <use href={'#' + uid + 'sand'} transform="translate(423 239) rotate(13) scale(.94)" />}
      <use
        href={'#' + uid + 'teal'}
        transform={
          duo
            ? 'translate(241 217) rotate(-11) scale(1.14)'
            : 'translate(310 219) rotate(-9) scale(1.18)'
        }
      />
    </svg>
  )
}

export function Login() {
  const [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [showPw, setShowPw] = useState(false)

  function sign(e) {
    e.preventDefault()
    if (busy) return
    const f = e.currentTarget
    setBusy(true)
    setError('')
    call('login', Object.fromEntries(new FormData(f)))
      .then(() => location.replace('/'))
      .catch((err) => {
        setError(err.message)
        f.elements.password.value = ''
        f.elements.password.focus()
        setBusy(false)
      })
  }

  return (
    <main className="sign-page">
      <div className="sign-intro">
        <span className="eyebrow">CUPDESK &nbsp; / &nbsp; DE</span>
        <div className="art-rings">
          <CupArt duo />
        </div>
        <div className="art-caption">
          <span>Reisebecher</span>
          <span>01 / 01</span>
        </div>
      </div>
      <section>
        <Logo />
        <div className="sign-box">
          <h1>登录运营工作台</h1>
          <p>管理德国站商品、订单与推广活动。</p>
          <form onSubmit={sign} method="post" action="/api/login">
            <Field title="账号">
              <Input
                autoComplete="username"
                name="username"
                placeholder="输入团队账号"
                required
                maxLength="40"
                autoFocus
              />
            </Field>
            <Field title="密码">
              <div className="password-wrap">
                <Input
                  autoComplete="current-password"
                  name="password"
                  type={showPw ? 'text' : 'password'}
                  placeholder="输入密码"
                  required
                  maxLength="128"
                />
                <button
                  type="button"
                  className="password-toggle"
                  aria-label={showPw ? '隐藏密码' : '显示密码'}
                  onClick={() => setShowPw((v) => !v)}
                >
                  {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </Field>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <Send busy={busy}>
              登录 <ArrowRight />
            </Send>
          </form>
          <small>
            <LockKeyhole size={14} aria-hidden="true" />
            仅限团队成员访问
          </small>
        </div>
        <footer>
          德国市场 <span>·</span> EUR <span>·</span> Europe/Berlin
        </footer>
      </section>
    </main>
  )
}

export function Offer({ slug }) {
  const [item, error, retry] = useLoad(() => call('public/offer/' + slug), [slug])
  const [failure, setFailure] = useState(false),
    [busy, setBusy] = useState(false)
  const key = useRef(crypto.randomUUID())

  async function ask(e) {
    e.preventDefault()
    const question = e.currentTarget.elements.question.value.trim()
    if (busy || !question) return
    setBusy(true)
    setFailure(false)
    try {
      const r = await call('public/offer/' + slug + '/questions', { question }, key.current)
      location.assign('/reply#' + r.receipt)
    } catch {
      setFailure(true)
      setBusy(false)
    }
  }

  return (
    <main className="offer" lang="de">
      <Logo />
      {error ? (
        <section>
          <div className="stack">
            <h1>Dieses Angebot ist zurzeit nicht verfügbar.</h1>
            <p className="muted">Bitte versuchen Sie es später erneut oder prüfen Sie den Link.</p>
            <div>
              <Button variant="outline" onClick={retry}>
                <RefreshCcw />
                Erneut laden
              </Button>
            </div>
          </div>
        </section>
      ) : !item ? (
        <section aria-label="Angebot wird geladen" role="status">
          <Skeleton className="h-80 w-full rounded-xl" />
          <div className="stack">
            <Skeleton className="h-5 w-28" />
            <Skeleton className="h-10 w-3/4" />
            <Skeleton className="h-7 w-24" />
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
        </section>
      ) : (
        <section>
          <div className="public-art">
            <CupArt />
            <small>Abbildung beispielhaft</small>
          </div>
          <div className="offer-detail">
            <span className="eyebrow">REISEBECHER</span>
            <h1>{item.title_de}</h1>
            <strong>{money(item.price_cents)}</strong>
            <p>{item.description_de}</p>
            <hr />
            <h2>Eine Frage zum Produkt?</h2>
            <form onSubmit={ask}>
              <Textarea
                name="question"
                aria-label="Ihre Frage"
                maxLength={500}
                minLength={3}
                placeholder="Wie können wir helfen?"
                required
              />
              <small>
                Bitte keine persönlichen Daten angeben. Ihre Frage wird an unser Team gesendet. Den Link
                zur Antwort erhalten Sie im nächsten Schritt.
              </small>
              <Send busy={busy}>
                Frage senden <ArrowUpRight />
              </Send>
              {failure && (
                <p className="error" role="alert">
                  Bitte prüfen Sie Ihre Eingabe und versuchen Sie es erneut.
                </p>
              )}
            </form>
          </div>
        </section>
      )}
    </main>
  )
}

export function Reply() {
  const code = location.hash.slice(1)
  const [n, setN] = useState(0)
  const [answer, error] = useLoad(
    () => (code ? call('public/reply', { receipt: code }) : Promise.reject(new Error('missing'))),
    [code, n],
  )
  const [done, setDone] = useState(false)
  const [manualCopy, setManualCopy] = useState(false)
  const loading = !answer && !error

  return (
    <main className="reply" lang="de">
      <Logo />
      <section>
        <ReceiptText size={30} aria-hidden="true" />
        {loading ? (
          <div className="skeleton-stack" role="status" aria-label="Antwort wird abgerufen">
            <Skeleton className="h-9 w-48" />
            <Skeleton className="h-20 w-full" />
            <Skeleton className="h-10 w-44" />
          </div>
        ) : (
          <>
            <h1>
              {error
                ? 'Link nicht gefunden'
                : answer.status === 'resolved'
                  ? 'Ihre Antwort'
                  : 'Ihre Anfrage'}
            </h1>
            {error ? (
              <p>Bitte prüfen Sie den Link und versuchen Sie es erneut.</p>
            ) : (
              <>
                <p>
                  {answer.answer_de ||
                    'Unser Team prüft Ihre Frage. Bewahren Sie diesen persönlichen Link auf und öffnen Sie ihn später erneut.'}
                </p>
                <div className="reply-actions">
                  <Button
                    onClick={async () => {
                      try {
                        await navigator.clipboard.writeText(location.href)
                        setDone(true)
                        setManualCopy(false)
                      } catch {
                        setManualCopy(true)
                      }
                    }}
                  >
                    {done ? (
                      <>
                        <CheckCircle2 />
                        Link kopiert
                      </>
                    ) : (
                      'Antwort-Link kopieren'
                    )}
                  </Button>
                  <Button variant="outline" onClick={() => setN(n + 1)}>
                    <RefreshCcw />
                    Aktualisieren
                  </Button>
                </div>
                {manualCopy && (
                  <div className="copy-url-fallback">
                    <small>Bitte kopieren Sie diesen Link manuell:</small>
                    <Input
                      readOnly
                      aria-label="Persönlicher Antwort-Link"
                      value={location.href}
                      onFocus={(e) => e.currentTarget.select()}
                    />
                  </div>
                )}
              </>
            )}
          </>
        )}
      </section>
    </main>
  )
}
