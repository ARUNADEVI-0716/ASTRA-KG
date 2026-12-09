import { MissionInput, missionExamples } from './MissionInput'
import { useEffect, useState } from 'react'
import { api, type Comparison, type Node, type Profile, type Result, type Search } from './api'
import { Empty, Heading, Icon, Panel, State, Tag, evidenceLink, human, route, useTask } from './ui'

export function Missions({ initial }: { initial: string }) {
  const [q, setQuery] = useState('')
  const [submitted, setSubmitted] = useState('')
  const [selected, setSelected] = useState<Node[]>([])
  const search = useTask<Result<Search>>()
  const profile = useTask<Result<Profile>>()
  const compare = useTask<Result<Comparison>>()
  const loadProfile = profile.run
  useEffect(() => { if (initial) void loadProfile(() => api.profile(initial)) }, [initial, loadProfile])
  function toggle(node: Node) {
    setSelected((items) => items.some((item) => item.node_id === node.node_id) ? items.filter((item) => item.node_id !== node.node_id) : items.length < 5 ? [...items, node] : items)
  }
  const info = profile.data?.data
  return <>
    <Heading title="Mission explorer" subtitle="Find documented missions, inspect their profiles, and compare source observations." />
    <div className="workspace-grid">
      <Panel title="Find a mission" subtitle="Type part of a mission name, then select a suggestion or submit your search.">
        <form className="inline-form" onSubmit={(event) => { event.preventDefault(); setSubmitted(q); void search.run(() => api.search(q)) }}>
          <label className="sr-only" htmlFor="mission-query">Mission search</label>
          <MissionInput id="mission-query" placeholder={missionExamples[0]} value={q} onChange={setQuery} required />
          <button className="button primary" aria-label="Search missions" disabled={search.loading}><Icon name="search" size={17} /></button>
        </form>
        <State loading={search.loading} error={search.error}>
          {search.data?.data.matches.length ? <div className="result-list">{search.data.data.matches.map((node) => <div className="search-result" key={node.node_id}>
            <button className="text-button" onClick={() => void loadProfile(() => api.profile(node.node_id))}>{node.name}</button>
            <label className="compare-check"><input type="checkbox" checked={selected.some((item) => item.node_id === node.node_id)} onChange={() => toggle(node)} aria-label={'Compare ' + node.name} />Compare</label>
          </div>)}</div> : <Empty>{search.data ? 'No matching missions.' : 'Search by mission name or canonical ID.'}</Empty>}
          {search.data?.data.next_offset != null && <button className="button subtle" onClick={() => {
            const offset = search.data?.data.next_offset; if (offset != null) void search.run(() => api.search(submitted, offset))
          }}>Next results <Icon name="arrow" size={15} /></button>}
          {search.data?.data.window_exhausted && <p className="notice">Search reached the backend result limit. Narrow the query for more specific matches.</p>}
        </State>
        <div className="selection-tray"><p>{selected.length ? 'Selected for comparison' : 'Select two to five missions to compare.'}</p>
          {selected.map((node) => <button className="button chip" key={node.node_id} onClick={() => toggle(node)} aria-label={'Remove ' + node.name}>{node.name} ×</button>)}
          <button className="button secondary" disabled={selected.length < 2 || compare.loading} onClick={() => void compare.run(() => api.compare(selected.map((node) => node.node_id)))}>Compare selected</button>
        </div>
      </Panel>
      <Panel title="Mission profile">
        <State loading={profile.loading} error={profile.error}>{info ? <>
          <div className="entity-heading"><h2>{info.entity.name}</h2><Tag value={info.entity.verification_status} /></div>
          {info.entity.description && <p>{info.entity.description}</p>}
          <div className="actions"><a className="button subtle" href={route('graph', { entity: info.entity.node_id })}>View graph</a><a className="button subtle" href={evidenceLink(info.entity.node_id)}>Inspect evidence</a></div>
          <dl className="facts">{Object.entries(info.observed_values).map(([key, values]) => <div key={key}><dt>{human(key)}</dt><dd>{values?.join(' · ') || 'Unavailable'}</dd></div>)}</dl>
          <p className="muted">{info.source_observations.length} returned observations · {info.audit.unresolved_conflict_count} unresolved findings</p>
          {info.related.length > 0 && <details><summary>Related graph records ({info.related.length})</summary><ul>{info.related.map((item) => <li key={item.relationship.edge_id}><a href={evidenceLink(item.relationship.edge_id, 'relationship')}>{item.entity.name}</a> <span className="muted">{human(item.relationship.relationship_type)}</span></li>)}</ul></details>}
          {profile.data?.metadata.truncated && <p className="notice">The profile was truncated by the backend.</p>}
        </> : <Empty>Select a mission to load its profile.</Empty>}</State>
      </Panel>
    </div>
    {(compare.data || compare.loading || compare.error) && <Panel title="Mission comparison">
      <State loading={compare.loading} error={compare.error}>{compare.data && <div className="table-scroll"><table><thead><tr><th>Observed field</th>{compare.data.data.missions.map((item) => <th key={item.entity.node_id}>{item.entity.name}</th>)}<th>Assessment</th></tr></thead>
        <tbody>{Object.entries(compare.data.data.fields).map(([field, row]) => <tr key={field}><th scope="row">{human(field)}</th>{row.by_mission.map((values, index) => <td key={index}>{values?.join(' · ') || 'Unavailable'}</td>)}<td>{human(row.comparison)}</td></tr>)}</tbody></table></div>}</State>
    </Panel>}
  </>
}
