import { missionExamples } from './MissionInput'
import { useEffect } from 'react'
import { api } from './api'
import { Empty, Heading, Icon, Panel, State, Tag, human, route, useTask, type IconName } from './ui'

const number = new Intl.NumberFormat()
export function Dashboard() {
  const { run, data, loading, error } = useTask<Awaited<ReturnType<typeof api.stats>>>()
  useEffect(() => { void run(api.stats) }, [run])
  const { run: loadPatterns, data: patterns, loading: insightsLoading, error: insightsError } = useTask<Awaited<ReturnType<typeof api.intelligence>>>()
  useEffect(() => { void loadPatterns(() => api.intelligence('patterns', '', '', '')) }, [loadPatterns])
  const stats = data?.data
  const partitions = Object.entries(stats?.relationship_partitions ?? {}).sort(([a], [b]) =>
    ['factual', 'derived', 'candidate'].indexOf(a) - ['factual', 'derived', 'candidate'].indexOf(b))
  const metrics: { title: string; value: number | undefined; icon: IconName; caption: string; color: string }[] = [
    { title: 'Graph nodes', value: stats?.node_count, icon: 'graph', caption: 'Across all entity types', color: 'sky' },
    { title: 'Relationships', value: stats?.relationship_count, icon: 'layers', caption: 'Across knowledge partitions', color: 'purple' },
    { title: 'Missions', value: stats?.node_labels.Mission, icon: 'missions', caption: 'Canonical Mission nodes', color: 'blue' },
    { title: 'Evidence spans', value: stats ? (stats.node_labels.EvidenceSpan ?? 0) : undefined, icon: 'evidence', caption: 'Stored source excerpts', color: 'teal' },
  ]
  return <>
    <Heading title="Overview" subtitle="Explore the mission record, from graph relationships to source evidence.">
      <button className="button subtle" onClick={() => { void run(api.stats); void loadPatterns(() => api.intelligence('patterns', '', '', '')) }} disabled={loading}>Refresh data</button>
    </Heading>
    <section className="hero">
      <div className="hero-content"><span className="hero-kicker"><span /> ASTRA-KG WORKSPACE</span>
        <h2>Space mission<br /><em>intelligence.</em></h2>
        <p>Explore missions, trace engineering evidence, and investigate the relationships behind the record.</p>
        <div className="actions"><a className="button primary" href={route('missions')}>Explore missions <Icon name="arrow" size={16} /></a>
          <a className="button glass" href={route('graph')}><Icon name="graph" size={17} /> Open knowledge graph</a></div>
      </div>
    </section>
    <Panel title="Explore a mission"><div className="actions">{missionExamples.map((name) => <a key={name} className="button subtle" href={route('missions', { entity: name })}>{name}</a>)}</div></Panel>
    <State loading={loading} error={error}>
      {stats ? <>
        <div className="section-label"><h2>Graph at a glance</h2><span><i className="status-dot" /> Live snapshot</span></div>
        <div className="metric-grid">{metrics.map((metric) => <article className="panel metric" key={metric.title}>
          <span className={'metric-icon ' + metric.color}><Icon name={metric.icon} /></span>
          <p>{metric.title}</p><strong>{metric.value === undefined ? '—' : number.format(metric.value)}</strong><small>{metric.caption}</small>
        </article>)}</div>
        <div className="dashboard-grid">
          <Panel title="Relationship partitions" subtitle="How the graph separates evidence and interpretation">
            <div className="segmented" aria-label="Proportions by knowledge partition">
              {partitions.map(([name, count]) => <span key={name} className={name} style={{ flexGrow: count }} title={`${name}: ${count}`} />)}
            </div>
            <div className="partition-list">{partitions.map(([name, count]) => <div key={name}><Tag value={name} /><strong>{number.format(count)}</strong>
              <span>{stats.relationship_count ? Math.round(count / stats.relationship_count * 100) : 0}%</span></div>)}</div>
          </Panel>
          <Panel title="Evidence and review" subtitle="Source coverage and open review items">
            <div className="review-list">
              {(['SourceDocument', 'FailureEvent'] as const).map((key) => <div key={key}><span>{human(key)}s</span><strong>{number.format(stats.node_labels[key] ?? 0)}</strong></div>)}
              <div><span>Unresolved conflicts</span><strong>{number.format(stats.conflict_statuses.unresolved ?? 0)}</strong></div>
              {Object.entries(stats.engineering_claim_statuses).map(([key, value]) => <div key={key}><Tag value={key} /><strong>{number.format(value)}</strong></div>)}
            </div>
          </Panel>
        </div>
      </> : !loading && <Empty>Graph statistics will appear when the backend is ready.</Empty>}
    </State>
    <Panel title="Mission insights" subtitle="Recurring subsystem groups with distinct documented mission events">
      <State loading={insightsLoading} error={insightsError}>
        {patterns?.data.items.length ? patterns.data.items.slice(0, 3).map((item, index) => <div className="timeline-row" key={index}>
          <div><strong>{item.name}</strong><p className="muted">{item.cases?.map((record) => record.mission.name).join(' · ')}</p></div>
          <Tag value={item.classification} />
        </div>) : <Empty>{patterns ? 'No qualifying recurring patterns were returned.' : 'Mission insights will appear when the graph is available.'}</Empty>}
        <a href={route('intelligence')} className="small-link">Explore engineering intelligence</a>
      </State>
    </Panel>
  </>
}
