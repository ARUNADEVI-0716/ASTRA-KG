import { MissionInput, missionExamples, subsystemExample } from './MissionInput'
import { useState } from 'react'
import { api, type Feature, type IntelItem, type Intelligence, type Result } from './api'
import { Citations, Empty, Heading, Panel, State, Tag, evidenceLink, human, useTask } from './ui'

const features: { id: Feature; label: string; description: string }[] = [
  { id: 'patterns', label: 'Failure patterns', description: 'Find recurrence across distinct missions with documented failures.' },
  { id: 'advisor', label: 'Risk and lesson advisor', description: 'Rank related historical cases by relevance, without estimating failure probability.' },
  { id: 'checklist', label: 'Verification checklist', description: 'Draft checks linked to attributed engineering lessons.' },
  { id: 'temporal', label: 'Temporal contradictions', description: 'Compare date observations while preserving precision and scope differences.' },
  { id: 'technology', label: 'Technology evolution', description: 'Compare documented technology use and observed launch chronology.' },
  { id: 'impact', label: 'What-if impact', description: 'Identify qualitative review targets from documented subsystem relationships.' },
  { id: 'uncertainty', label: 'Evidence uncertainty', description: 'Review coverage, unresolved findings and verification status.' },
]
function IntelligenceCard({ item }: { item: IntelItem }) {
  const title = item.name || item.documented_case?.mission.name || item.action ||
    (item.field && human(item.field)) || item.observed_uses?.[0]?.technology.name ||
    item.documented_trace?.historical_case.mission.name || 'Evidence assessment'
  const score = item.relevance_score ?? item.score
  const citations = (item.citations ?? []).map((source) => 'citation' in source ? source.citation : source)
  return <Panel className="intel-card">
    <div className="entity-heading"><h2>{title}</h2><Tag value={item.classification} /></div>
    {score != null && <div className="score"><div><span>Relevance score</span><strong>{score} / 100</strong></div><meter min="0" max="100" value={score}>{score}</meter></div>}
    {item.reasons && <ul>{item.reasons.map((reason) => <li key={reason.reason}>{human(reason.reason)} <strong>+{reason.points}</strong></li>)}</ul>}
    {item.distinct_mission_support_count != null && <p>{item.distinct_mission_support_count} distinct supporting mission instances</p>}
    {(item.cases ?? (item.documented_case ? [item.documented_case] : [])).map((record) => <div className="timeline-row" key={record.failure.node_id}><span>{record.mission.name}</span><a href={evidenceLink(record.failure.node_id)}>{record.failure.name}</a></div>)}
    {item.derived_lessons?.map(({ lesson }) => <p key={lesson.node_id}><Tag value="derived lesson" /> {lesson.name}</p>)}
    {item.lesson && <p>Supporting lesson: <a href={evidenceLink(item.lesson.node_id)}>{item.lesson.name}</a></p>}
    {item.evidence_to_record && <p>{item.evidence_to_record} <span className="muted">Acceptance criteria: {item.acceptance_criteria ?? 'Review required'}</span></p>}
    {item.observations && <div className="actions">{item.observations.map((observation, i) => <span className="observation" key={i}>{observation.value}</span>)}</div>}
    {item.observed_uses?.map((use) => <div className="timeline-row" key={use.mission.node_id}><strong>{use.mission.name}</strong><span>{use.compatible_launch_interval?.join(' → ') ?? 'Launch date unavailable'}</span></div>)}
    {item.potential_impact && <><p>{item.potential_impact}</p><Tag value={item.scenario ?? 'hypothetical'} /></>}
    {item.coverage && <p><Tag value={item.coverage.classification} /> {item.coverage.direct_span_count} direct spans · {item.coverage.document_count} documents</p>}
    {item.verification_status && <Tag value={item.verification_status} />}
    {item.unresolved_findings?.map((finding) => <p key={finding.finding_id}>{human(finding.field)} · <Tag value={finding.verification_status} /></p>)}
    {citations.length > 0 && <details><summary>Supporting citations ({citations.length})</summary><Citations citations={citations} /></details>}
  </Panel>
}
export function IntelligencePage() {
  const [feature, setFeature] = useState<Feature>('patterns')
  const [input, setInput] = useState('')
  const [other, setOther] = useState('')
  const [option, setOption] = useState('degradation')
  const [view, setView] = useState<Feature | null>(null)
  const task = useTask<Result<Intelligence>>()
  const selected = features.find((item) => item.id === feature)!
  return <>
    <Heading title="Engineering intelligence" subtitle="Analyze historical cases and generate reviewable engineering outputs." />
    <div className="intel-grid"><Panel title="Analysis tools" className="intel-nav">
      {features.map((item) => <button key={item.id} className={feature === item.id ? 'active' : ''} aria-pressed={feature === item.id} onClick={() => {
        setFeature(item.id); setInput(''); setOther(''); setOption(item.id === 'uncertainty' ? 'node' : 'degradation'); setView(null)
      }}>{item.label}</button>)}
    </Panel><div className="result-stack"><Panel title={selected.label} subtitle={selected.description}>
      <form className="inline-form wrap" onSubmit={(event) => { event.preventDefault(); setView(feature); void task.run(() => api.intelligence(feature, input, other, option)) }}>
        <label>{feature === 'patterns' ? 'Subsystem (optional)' : feature === 'impact' ? 'Subsystem' : feature === 'uncertainty' ? 'Record identifier' : 'Mission'}
          <MissionInput value={input} onChange={setInput} required={feature !== 'patterns'} useIds={feature === 'uncertainty'} suggestions={feature !== 'patterns' && feature !== 'impact' && (feature !== 'uncertainty' || option === 'node')} placeholder={feature === 'patterns' || feature === 'impact' ? subsystemExample : feature === 'uncertainty' ? 'Search for a mission or enter an ID' : missionExamples[feature === 'technology' ? 1 : 0]} /></label>
        {feature === 'technology' && <label>Compare with<MissionInput value={other} onChange={setOther} required placeholder={missionExamples[2] ?? missionExamples[0]} /></label>}
        {feature === 'impact' && <label>Scenario<select value={option} onChange={(e) => setOption(e.target.value)}><option value="degradation">Degradation</option><option value="unavailability">Unavailability</option></select></label>}
        {feature === 'uncertainty' && <label>Record type<select value={option} onChange={(e) => setOption(e.target.value)}><option value="node">Node</option><option value="relationship">Relationship</option><option value="claim">Claim</option></select></label>}
        <button className="button primary" disabled={task.loading}>Run analysis</button>
      </form>
    </Panel>
    {view === feature && <State loading={task.loading} error={task.error}>
      {task.data && <>
        {task.data.metadata.truncated && <p className="notice">Results were truncated by the backend.</p>}
        {task.data.data.items.length ? task.data.data.items.map((item, i) => <IntelligenceCard item={item} key={i} />) : <Panel><Empty>No supported results were returned.</Empty></Panel>}
        {task.data.data.gaps.length > 0 && <Panel title="Scope and limitations"><ul>{task.data.data.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul></Panel>}
      </>}
    </State>}</div></div>
  </>
}
