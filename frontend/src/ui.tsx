import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, type Citation, type Kind } from './api'

const icons = {
  dashboard: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  missions: 'M3 13a9 9 0 1 0 18 0 9 9 0 0 0-18 0 M3 15c6-6 12-8 20-9 M12 2v2',
  graph: 'M5 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4 M19 4a2 2 0 1 0 0 4 2 2 0 0 0 0-4 M12 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4 M7 6h10 M6 8l5 8 M18 8l-5 8',
  intelligence: 'M12 2l9 5v10l-9 5-9-5V7z M8 11l3 3 5-6',
  chat: 'M4 5h16v12H9l-5 4z M8 10h8 M8 13h5',
  evidence: 'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6',
  search: 'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14 M15 15l5 5',
  arrow: 'M4 12h15 M13 6l6 6-6 6',
  link: 'M14 4h6v6 M20 4l-9 9 M18 13v6H5V6h6',
  shield: 'M12 3l8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6z M8 12l3 3 5-6',
  layers: 'M12 3l9 5-9 5-9-5z M3 12l9 5 9-5 M3 16l9 5 9-5',
  orbit: 'M12 12m-3 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M3 12c0-2 4-5 9-5s9 3 9 5-4 5-9 5-9-3-9-5z M12 3c2 0 5 4 5 9s-3 9-5 9-5-4-5-9 3-9 5-9z',
}
export type IconName = keyof typeof icons
export function Icon({ name, size = 19 }: { name: IconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={icons[name]} /></svg>
}
export const human = (value: string) => value.replaceAll('_', ' ').replace(/([a-z])([A-Z])/g, '$1 $2')
export function route(page: string, params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return '#' + page + (query ? '?' + query : '')
}
export function evidenceLink(identifier: string, kind: Kind = 'node') { return route('evidence', { identifier, kind }) }
export function currentRoute() {
  const [page, parameters] = (window.location.hash.slice(1) || window.location.pathname.replace(/^\/+|\/+$/g, '') + window.location.search).split('?')
  return { page: page || 'dashboard', params: new URLSearchParams(parameters) }
}
export function Tag({ value }: { value: string }) {
  const tone = /pending|unverified|candidate|unresolved|missing|conflict/i.test(value) ? 'amber' :
    /derived|hypothetical|draft/i.test(value) ? 'violet' : 'cyan'
  return <span className={'tag ' + tone}>{human(value)}</span>
}
export function Panel({ title, subtitle, children, className = '' }: { title?: string; subtitle?: string; children: ReactNode; className?: string }) {
  return <section className={'panel ' + className}>{title && <header className="panel-head"><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</header>}{children}</section>
}
export function Heading({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return <header className="page-heading"><div><h1>{title}</h1><p>{subtitle}</p></div>{children}</header>
}
export function Empty({ children }: { children: ReactNode }) { return <div className="empty">{children}</div> }
export function State({ loading, error, children }: { loading: boolean; error: Error | null; children: ReactNode }) {
  if (loading) return <p role="status" className="empty loading">Loading from ASTRA-KG…</p>
  if (error) return <div role="alert" className="notice alert">{error.message}
    {error instanceof ApiError && error.choices.length > 0 && <ul>{error.choices.filter((node) => node.node_id && node.name).map((node) =>
      <li key={node.node_id}><a href={route('missions', { entity: node.node_id })}>{node.name}</a> · {human(node.entity_type)}</li>)}</ul>}
  </div>
  return children
}
export function useTask<T>() {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const request = useRef(0)
  useEffect(() => () => { request.current++ }, [])
  const run = useCallback(async (action: () => Promise<T>) => {
    const sequence = ++request.current
    setLoading(true); setError(null); setData(null)
    try {
      const result = await action()
      if (sequence === request.current) setData(result)
      return sequence === request.current ? result : null
    } catch (failure) {
      if (sequence === request.current) setError(failure instanceof Error ? failure : new ApiError('Request failed.'))
      return null
    } finally {
      if (sequence === request.current) setLoading(false)
    }
  }, [])
  return { data, loading, error, run }
}
export function safeUrl(value?: string | null) {
  if (!value) return null
  try { const url = new URL(value); return ['https:', 'http:'].includes(url.protocol) && !url.username && !url.password ? url.href : null } catch { return null }
}
export function Citations({ citations }: { citations: Citation[] }) {
  if (!citations.length) return <p className="muted">No citations returned.</p>
  return <div className="citation-list">{citations.map((citation, index) => {
    const url = safeUrl(citation.url)
    const title = citation.title || citation.document_id || citation.source_record_id || url || 'Source reference'
    return <article className="citation" key={index}>
      <div>{url ? <a href={url} target="_blank" rel="noreferrer">{title} <Icon name="link" size={13} /></a> : <strong>{title}</strong>}</div>
      <div className="muted">{[citation.page_number != null ? 'Page ' + citation.page_number : '', citation.source_field, citation.start_offset != null && citation.end_offset != null ? `Offsets ${citation.start_offset}–${citation.end_offset}` : '', citation.verification_status ? human(citation.verification_status) : ''].filter(Boolean).join(' · ')}</div>
      {citation.excerpt && <blockquote>{citation.excerpt}</blockquote>}
      {citation.document_id && <a className="small-link" href={evidenceLink(citation.document_id)}>Inspect source</a>}
    </article>
  })}</div>
}
