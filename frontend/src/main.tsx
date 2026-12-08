import { StrictMode, Suspense, lazy, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api } from './api'
import { ChatPage } from './Chat'
import { Dashboard } from './Dashboard'
import { EvidencePage } from './Evidence'
import { IntelligencePage } from './Intelligence'
import { Missions } from './Missions'
import { Icon, currentRoute, route, type IconName } from './ui'
import './styles.css'

const GraphPage = lazy(() => import('./Graph').then((module) => ({ default: module.GraphPage })))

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
  useEffect(() => {
    let active = true
    async function check() {
      try {
        await api.live()
        const ready = await api.ready().catch(() => null)
        if (active) setHealth(ready ? { state: 'ready', text: 'Backend connected' } : { state: 'error', text: 'Graph unavailable' })
      } catch {
        if (active) setHealth({ state: 'error', text: 'Backend offline' })
      }
    }
    void check()
    const timer = window.setInterval(() => void check(), 30000)
    return () => { active = false; window.clearInterval(timer) }
  }, [])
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
      <main className="main-content">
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
