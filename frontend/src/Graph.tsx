import { MissionInput, missionExamples } from './MissionInput'
import cytoscape, { type Core } from 'cytoscape'
import { useEffect, useRef, useState } from 'react'
import { api, type Graph, type Kind, type Result } from './api'
import { Empty, Heading, Panel, State, Tag, evidenceLink, human, useTask } from './ui'

const filters = ['PART_OF', 'CARRIES', 'LAUNCHED_BY', 'EXPERIENCED_FAILURE', 'AFFECTS_SUBSYSTEM', 'CAUSED_BY', 'HAS_OBSERVATION', 'ASSOCIATED_WITH_LAUNCH', 'PARTICIPATED_IN']
type Selected = { identifier: string; kind: Kind; name: string; status: string }
function Canvas({ graph, choose }: { graph: Graph; choose: (item: Selected) => void }) {
  const host = useRef<HTMLDivElement>(null)
  const instance = useRef<Core | null>(null)
  useEffect(() => {
    const cy = cytoscape({
      container: host.current,
      elements: [
        ...graph.nodes.map((node) => ({ group: 'nodes' as const, data: { id: node.node_id, label: node.name, type: node.entity_type } })),
        ...graph.edges.map((edge) => ({ group: 'edges' as const, data: { id: edge.edge_id, source: edge.source_node_id, target: edge.target_node_id, label: human(edge.relationship_type) } })),
      ],
      layout: { name: 'cose', animate: false, randomize: false, padding: 38 },
      minZoom: 0.2, maxZoom: 3, wheelSensitivity: 0.24,
      style: [
        { selector: 'node', style: { 'background-color': '#5ad9f0', 'border-width': 2, 'border-color': '#2f6079', label: 'data(label)', color: '#f0f4ff', 'font-size': 11, 'text-wrap': 'wrap', 'text-max-width': '105px', 'text-margin-y': 8, 'text-valign': 'bottom', 'text-outline-width': 2, 'text-outline-color': '#101a31' } },
        { selector: 'node[type="Mission"], node[type="Lander"], node[type="Orbiter"]', style: { 'background-color': '#b69aff', width: 41, height: 41 } },
        { selector: 'edge', style: { width: 1.4, 'line-color': '#476484', 'target-arrow-color': '#6b91ad', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier' } },
        { selector: ':selected', style: { 'background-color': '#fff', 'line-color': '#a18bfb', 'target-arrow-color': '#a18bfb', 'border-width': 3, 'border-color': '#a18bfb' } },
      ],
    })
    instance.current = cy
    cy.on('tap', 'node', (event) => { const node = graph.nodes.find((item) => item.node_id === event.target.id()); if (node) choose({ identifier: node.node_id, kind: 'node', name: node.name, status: node.verification_status }) })
    cy.on('tap', 'edge', (event) => { const edge = graph.edges.find((item) => item.edge_id === event.target.id()); if (edge) choose({ identifier: edge.edge_id, kind: 'relationship', name: human(edge.relationship_type), status: edge.partition }) })
    const observer = new ResizeObserver(() => cy.resize())
    if (host.current) observer.observe(host.current)
    return () => { observer.disconnect(); cy.destroy(); instance.current = null }
  }, [graph, choose])
  function zoom(factor: number) {
    const cy = instance.current
    if (cy) cy.zoom({ level: cy.zoom() * factor, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } })
  }
  return <div className="graph-host"><div ref={host} className="cytoscape" aria-label="Interactive knowledge graph" /><div className="zoom-tools">
    <button className="button subtle" onClick={() => zoom(1.3)} aria-label="Zoom in">+</button>
    <button className="button subtle" onClick={() => zoom(1 / 1.3)} aria-label="Zoom out">−</button>
    <button className="button subtle" onClick={() => instance.current?.fit(undefined, 35)}>Fit</button>
  </div></div>
}

export function GraphPage({ initial, initialTarget }: { initial: string; initialTarget: string }) {
  const [entity, setEntity] = useState(initial)
  const [target, setTarget] = useState(initialTarget)
  const [depth, setDepth] = useState(initialTarget ? 3 : 1)
  const [rules, setRules] = useState<string[]>([])
  const [selected, select] = useState<Selected | null>(null)
  const graph = useTask<Result<Graph>>()
  const run = graph.run
  useEffect(() => {
    if (initial) void run(() => initialTarget ? api.path(initial, initialTarget, 3, []) : api.graph(initial, 1, []))
  }, [initial, initialTarget, run])
  return <>
    <Heading title="Knowledge graph" subtitle="Explore factual connections and inspect the sources behind graph records." />
    <Panel><form className="graph-form" onSubmit={(event) => { event.preventDefault(); select(null); void run(() => target ? api.path(entity, target, depth, rules) : api.graph(entity, depth, rules)) }}>
      <label>Start entity<MissionInput required value={entity} onChange={setEntity} placeholder={missionExamples[1]} /></label>
      <label>Path target (optional)<MissionInput value={target} onChange={setTarget} placeholder={missionExamples[2] ?? missionExamples[0]} /></label>
      <label>Depth<select value={depth} onChange={(e) => setDepth(Number(e.target.value))}>{[1, 2, 3].map((value) => <option key={value} value={value}>{value} hop{value === 1 ? '' : 's'}</option>)}</select></label>
      <button className="button primary" disabled={graph.loading}>Load graph</button>
      <details className="graph-filters"><summary>Relationship filters {rules.length ? '(' + rules.length + ')' : ''}</summary><div className="filter-list">{filters.map((rule) => <label key={rule}><input type="checkbox" checked={rules.includes(rule)} onChange={() => setRules(rules.includes(rule) ? rules.filter((value) => value !== rule) : [...rules, rule])} />{human(rule)}</label>)}</div></details>
    </form></Panel>
    <State loading={graph.loading} error={graph.error}>
      {!graph.data ? <Panel><Empty>Enter a mission name or canonical ID to load its neighborhood.</Empty></Panel> : graph.data.data.nodes.length ? <div className="graph-grid">
        <Panel title={graph.data.data.paths ? 'Path view' : 'Graph view'} className="graph-panel"><Canvas graph={graph.data.data} choose={select} />
          <p className="muted graph-meta">{graph.data.data.nodes.length} nodes · {graph.data.data.edges.length} factual edges{graph.data.metadata.truncated ? ' · Bounded result' : ''}</p>
          {graph.data.data.paths?.map((path, i) => <div className="graph-meta" key={i}>Path {i + 1} · {path.length} hops
            {graph.data?.data.evidence_coverage?.[i] && ' · ' + Object.entries(graph.data.data.evidence_coverage[i].counts).map(([key, count]) => `${count} ${human(key)}`).join(' · ')}</div>)}
        </Panel>
        <Panel title="Inspect graph records"><div className="inspector">{selected ? <><h3>{selected.name}</h3><Tag value={selected.status} /><div className="actions">
          <a className="button secondary" href={evidenceLink(selected.identifier, selected.kind)}>Inspect evidence</a>
          {selected.kind === 'node' && <button className="button subtle" onClick={() => { setEntity(selected.identifier); setTarget(''); select(null); void run(() => api.graph(selected.identifier, depth, rules, true)) }}>Explore neighbors</button>}
        </div></> : <p className="muted">Select a node or relationship in the graph or the lists below.</p>}</div>
          <details open><summary>Nodes ({graph.data.data.nodes.length})</summary><div className="list-scroll">{graph.data.data.nodes.map((node) => <button className="text-button" key={node.node_id} onClick={() => select({ identifier: node.node_id, kind: 'node', name: node.name, status: node.verification_status })}>{node.name}</button>)}</div></details>
          <details><summary>Relationships ({graph.data.data.edges.length})</summary><div className="list-scroll">{graph.data.data.edges.map((edge) => <button className="text-button" key={edge.edge_id} onClick={() => select({ identifier: edge.edge_id, kind: 'relationship', name: human(edge.relationship_type), status: edge.partition })}>{human(edge.relationship_type)} · {graph.data?.data.nodes.find((node) => node.node_id === edge.source_node_id)?.name}</button>)}</div></details>
        </Panel>
      </div> : <Panel><Empty>No graph paths returned for these filters.</Empty></Panel>}
    </State>
  </>
}
