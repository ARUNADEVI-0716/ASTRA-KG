import { MissionInput } from './MissionInput'
import { useEffect, useState } from 'react'
import { api, type Kind } from './api'
import { Citations, Empty, Heading, Panel, State, Tag, human, safeUrl, useTask } from './ui'

export function EvidencePage({ initial, initialKind }: { initial: string; initialKind: Kind }) {
  const [identifier, setIdentifier] = useState(initial)
  const [kind, setKind] = useState<Kind>(initialKind)
  const [view, setView] = useState('citations')
  const { run, data, loading, error } = useTask<[
    Awaited<ReturnType<typeof api.evidence>>, Awaited<ReturnType<typeof api.provenance>>, Awaited<ReturnType<typeof api.conflicts>>
  ]>()
  useEffect(() => {
    if (initial) void run(() => Promise.all([api.evidence(initial, initialKind), api.provenance(initial, initialKind), api.conflicts(initial, initialKind)]))
  }, [initial, initialKind, run])
  const evidence = data?.[0].data
  return <>
    <Heading title="Evidence explorer" subtitle="Inspect citations, source observations, and unresolved findings." />
    <Panel><form className="inline-form wrap" onSubmit={(event) => {
      event.preventDefault(); void run(() => Promise.all([api.evidence(identifier, kind), api.provenance(identifier, kind), api.conflicts(identifier, kind)]))
    }}>
      <label>Record identifier<MissionInput useIds suggestions={kind === 'node'} value={identifier} onChange={setIdentifier} required placeholder={kind === 'node' ? 'Type a mission name and select its ID' : 'Paste an ID from a graph or citation result'} /></label>
      <label>Record type<select value={kind} onChange={(event) => setKind(event.target.value as Kind)}><option value="node">Node</option><option value="relationship">Relationship</option><option value="claim">Engineering claim</option></select></label>
      <button className="button primary" disabled={loading}>Inspect record</button>
    </form></Panel>
    <State loading={loading} error={error}>{evidence && data ? <Panel>
      <div className="entity-heading"><h2>{'name' in evidence.target ? evidence.target.name : human(evidence.target.relationship_type)}</h2><Tag value={evidence.target.verification_status} /><Tag value={evidence.coverage.classification} /></div>
      <p className="muted">{evidence.coverage.direct_span_count} direct spans · {evidence.coverage.document_count} source documents</p>
      {data.some((result) => result.metadata.truncated) && <p className="notice">One or more audit views were truncated.</p>}
      {evidence.missing_references.length > 0 && <details><summary>Missing references ({evidence.missing_references.length})</summary><ul>{evidence.missing_references.map((item) => <li key={item.reference_id + item.reason}>{item.reference_id} · {human(item.reason)}</li>)}</ul></details>}
      <div className="tabs" aria-label="Evidence views">{['citations', 'provenance', 'conflicts'].map((item) => <button className={view === item ? 'active' : ''} aria-pressed={view === item} onClick={() => setView(item)} key={item}>{human(item)}</button>)}</div>
      {view === 'citations' && <Citations citations={evidence.citations} />}
      {view === 'provenance' && <>
        <p>{data[1].data.links.length} returned provenance links · {data[1].data.observations.length} source observations</p>
        {data[1].data.source_nodes.map((item) => <div className="timeline-row" key={item.node_id}><strong>{item.name}</strong><Tag value={item.verification_status} /></div>)}
        {data[1].data.observations.map((item) => <details key={item.observation_id}><summary>{item.observation_id}</summary>
          {safeUrl(item.url) && <a href={safeUrl(item.url)!} target="_blank" rel="noreferrer">Open source observation</a>}
          <dl className="facts">{Object.entries(item.values).filter(([, values]) => values?.length).map(([key, values]) => <div key={key}><dt>{human(key)}</dt><dd>{values?.join(' · ')}</dd></div>)}</dl>
        </details>)}
      </>}
      {view === 'conflicts' && (data[2].data.unresolved_findings.length ? data[2].data.unresolved_findings.map((finding) => <article className="finding" key={finding.finding_id}>
        <div className="entity-heading"><h3>{human(finding.field)}</h3><Tag value={finding.verification_status} /></div><p>{human(finding.category)}</p>
        {finding.sides.map(({ stored_reference: side }, index) => <p key={index}>{side.value ?? 'Value unavailable'} · {safeUrl(side.url) ? <a href={safeUrl(side.url)!} target="_blank" rel="noreferrer">Source observation</a> : side.source_record_id ?? 'Source unavailable'}</p>)}
      </article>) : <Empty>No unresolved findings were returned for this record.</Empty>)}
    </Panel> : <Panel><Empty>Select a graph record to inspect its evidence.</Empty></Panel>}</State>
  </>
}
