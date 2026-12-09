import { StrictMode, Suspense, lazy, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, setViewerToken } from './api'
import { ChatPage } from './Chat'
import { Dashboard } from './Dashboard'
import { EvidencePage } from './Evidence'
import { IntelligencePage } from './Intelligence'
import { Missions } from './Missions'
import { Icon, currentRoute, route, type IconName } from './ui'
import './styles.css'

const GraphPage = lazy(() => import('./Graph').then((module) => ({ default: module.GraphPage })))

const publicDemo = import.meta.env.VITE_ASTRA_PUBLIC_DEMO === 'true'

const navigation: { id: IconName; label: string }[] = [
  { id: 'dashboard', label: 'Overview' }, { id: 'missions', label: 'Mission Explorer' },
  { id: 'graph', label: 'Knowledge Graph' }, { id: 'intelligence', label: 'Engineering Intelligence' },
  { id: 'chat', label: 'GraphRAG Assistant' }, { id: 'evidence', label: 'Evidence Explorer' },
]
function App() {
  const [location, setLocation] = useState(currentRoute)
  const [health, setHealth] = useState<{ text: string; state: string }>({ text: 'Checking backend', state: 'pending' })
  useEffect(() => {
    const update = () => { setLocation(currentRoute()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  const [accessVersion, refreshAccess] = useState(0)
  const [accessForm, showAccessForm] = useState(false)
  const [accessRequired, setAccessRequired] = useState(false)
  useEffect(() => {
    let active = true
    async function check() {
      try {
        await api.live()
        await api.ready()
        if (active) {
          setAccessRequired(false)
          setHealth({ state: 'ready', text: 'Backend connected' })
        }
      } catch (error) {
        if (active) {
          const required = !publicDemo && error instanceof ApiError && error.status === 401
          setAccessRequired(required)
          setHealth({ state: 'error', text: required ? 'Access required' : 'Backend unavailable' })
        }
      }
    }
    void check()
    const timer = window.setInterval(() => void check(), 30000)
    return () => { active = false; window.clearInterval(timer) }
  }, [accessVersion])
  const info = navigation.find((item) => item.id === location.page)
  const key = location.params.toString()
  const kind = location.params.get('kind')
  return <div className="app-shell">
    <aside className="sidebar">
      <a href={route('dashboard')} className="brand"><span className="brand-mark"><Icon name="orbit" size={25} /></span><span><strong>ASTRA<span className="accent">-KG</span></strong><small>MISSION INTELLIGENCE</small></span></a>
      <nav aria-label="Main navigation">
        <span className="nav-group">WORKSPACE</span>
        {navigation.map((item) => <a key={item.id} className={info?.id === item.id ? 'nav-link active' : 'nav-link'} href={route(item.id)} aria-current={info?.id === item.id ? 'page' : undefined}>
          <Icon name={item.id} /> <span>{item.label}</span></a>)}
      </nav>
      <div className="sidebar-foot"><span className="metric-icon sky"><Icon name="shield" size={16} /></span><div><strong>Evidence first</strong><span>Read-only graph access</span></div></div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div><span className="muted">Workspace</span><span className="crumb">/</span><strong>{info?.label ?? 'Page not found'}</strong></div>
        <div className="health" role="status"><i className={'status-dot ' + health.state} />{health.text}</div>
      </header>
      <main className="main-content" key={accessVersion}>
        {import.meta.env.VITE_ASTRA_FICTIONAL_DEMO === 'true' && <div className="notice" role="note">
          Fictional demo graph. Missions, failures, evidence and recommendations are simulated teaching examples.
        </div>}
        {import.meta.env.VITE_ASTRA_FICTIONAL_DEMO !== 'true' && import.meta.env.VITE_ASTRA_REAL_GRAPH === 'true' &&
          <div className="notice" role="note">
            Real mission metadata and attributed failure summaries. Derived engineering suggestions require review.
            Some evidence is available by source link only.
          </div>}
        <div className="actions" style={{ marginBottom: accessRequired || accessForm ? 14 : 0 }}>
          {!publicDemo && (accessRequired || accessForm || accessVersion > 0) && <button className="button subtle"
            onClick={() => showAccessForm(!accessForm)}>Workspace access</button>}
        </div>
        {!publicDemo && accessForm && <form className="panel inline-form wrap" onSubmit={(event) => {
          event.preventDefault()
          const form = event.currentTarget
          setViewerToken(String(new FormData(form).get('token') ?? ''))
          form.reset()
          showAccessForm(false)
          refreshAccess((current) => current + 1)
        }}>
          <label>Workspace access token<input name="token" type="password" autoComplete="off" maxLength={200} required /></label>
          <button className="button primary">Unlock</button>
          <button className="button subtle" type="button" onClick={() => {
            setViewerToken(''); showAccessForm(false); refreshAccess((current) => current + 1)
          }}>Clear access</button>
        </form>}
        {location.page === 'dashboard' && <Dashboard />}
        {location.page === 'missions' && <Missions key={key} initial={location.params.get('entity') ?? ''} />}
        {location.page === 'graph' && <Suspense fallback={<p className="empty loading" role="status">Loading graph workspace…</p>}><GraphPage key={key} initial={location.params.get('entity') ?? ''} initialTarget={location.params.get('target') ?? ''} /></Suspense>}
        {location.page === 'intelligence' && <IntelligencePage />}
        {location.page === 'chat' && <ChatPage />}
        {location.page === 'evidence' && <EvidencePage key={key} initial={location.params.get('identifier') ?? ''} initialKind={kind === 'relationship' || kind === 'claim' ? kind : 'node'} />}
        {!info && <><h1>Page not found</h1><a href={route('dashboard')}>Return to overview</a></>}
      </main>
    </div>
  </div>
}
createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
