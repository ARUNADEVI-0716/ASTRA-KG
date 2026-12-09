import { missionExamples } from './MissionInput'
import { useState } from 'react'
import { api, type Chat as Reply } from './api'
import { Citations, Empty, Heading, Icon, Panel, Tag, evidenceLink, human, route, useTask } from './ui'

type Turn = { question: string; reply: Reply }
export function ChatPage() {
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [citation, setCitation] = useState<{ turn: number; key: string } | null>(null)
  const task = useTask<Reply>()
  async function send(text: string) {
    if (!text.trim() || task.loading) return
    const reply = await task.run(() => api.chat(text.trim(), turns.at(-1)?.reply.context))
    if (reply) { setTurns((previous) => [...previous, { question: text.trim(), reply }]); setQuestion('') }
  }
  return <>
    <Heading title="GraphRAG assistant" subtitle="Ask graph-grounded questions and follow the supporting evidence.">
      <button className="button subtle" disabled={task.loading || !turns.length} onClick={() => { setTurns([]); setCitation(null) }}>New conversation</button>
    </Heading>
    <div className="chat-grid"><Panel title="Conversation" className="conversation">
      <div className="messages" role="log" aria-label="Conversation messages" aria-live="polite">
        {!turns.length && <Empty>Ask about a mission, a graph path, or a documented engineering case.</Empty>}
        {turns.map(({ question: prompt, reply }, i) => <article className="turn" key={i}>
          <div className="prompt">{prompt}</div>
          <div className="reply"><div className="entity-heading"><strong>ASTRA-KG</strong><Tag value={reply.status} /></div>
            {reply.statements.length ? reply.statements.map((statement) => <div className="statement" key={statement.statement_id}><Tag value={statement.classification} /><p>{statement.text} {statement.citation_ids.map((id) =>
              <button className="citation-button" key={id} onClick={() => setCitation({ turn: i, key: id })} aria-label={'Inspect citation ' + id}>[{id}]</button>)}</p></div>) : <p>{reply.answer}</p>}
            {reply.uncertainty.length > 0 && <div className="notice"><strong>Uncertainty</strong><ul>{reply.uncertainty.map((gap, j) => <li key={j}>{gap}</li>)}</ul></div>}
            <div className="actions">{reply.clarification_options.map((node, index) => <button key={node.node_id} className="button subtle" disabled={task.loading} onClick={() => void send(String(index + 1))}>{node.name}</button>)}</div>
            {reply.supporting_paths.length > 0 && <details><summary>Supporting graph paths ({reply.supporting_paths.length})</summary>{reply.supporting_paths.map((path, index) => <div className="path-links" key={index}>
              {path.node_ids.map((id, j) => <span key={j}><a href={evidenceLink(id)}>{id}</a>{j < path.edge_ids.length ? ' → ' : ''}</span>)}
              {path.length > 0 && <a className="small-link" href={route('graph', { entity: path.node_ids[0], target: path.node_ids.at(-1) ?? '' })}>Open in graph explorer</a>}
              {path.edge_ids.map((id, j) => <a className="small-link" key={id} href={evidenceLink(id, 'relationship')}>Inspect edge {j + 1}</a>)}</div>)}</details>}
            <p className="muted chat-meta">{human(reply.provider)} · {Math.round(reply.latency_ms)} ms</p>
          </div>
        </article>)}
        {task.loading && <p role="status" className="loading">Retrieving graph evidence…</p>}
      </div>
      {task.error && <div role="alert" className="notice alert">{task.error.message}</div>}
      {!turns.length && <div className="actions" aria-label="Sample questions">
        {[`Tell me about ${missionExamples[0]}`, `Compare ${missionExamples[1]} and ${missionExamples[2] ?? missionExamples[0]}`].map((prompt) =>
          <button key={prompt} type="button" className="button subtle" disabled={task.loading} onClick={() => void send(prompt)}>{prompt}</button>)}
      </div>}
      <form className="inline-form chat-form" onSubmit={(e) => { e.preventDefault(); void send(question) }}>
        <label className="sr-only" htmlFor="chat-question">Question</label>
        <input id="chat-question" required maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask a question about the mission graph…" />
        <button className="button primary" disabled={task.loading || !question.trim()} aria-label="Send question"><Icon name="arrow" /></button>
      </form>
    </Panel><Panel title="Citation inspector">
      {citation && turns[citation.turn]?.reply.citations[citation.key] ? <><p><Tag value={citation.key} /></p><Citations citations={[turns[citation.turn].reply.citations[citation.key]]} /></> : <Empty>Select an inline citation to inspect its source.</Empty>}
    </Panel></div>
  </>
}
