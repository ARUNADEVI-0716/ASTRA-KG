export type Node = { node_id: string; name: string; entity_type: string; canonical_entity_id: string | null; verification_status: string; description: string | null; source_ids: string[]; aliases: string[] }
export type Edge = { edge_id: string; source_node_id: string; target_node_id: string; relationship_type: string; partition: string; verification_status: string }
export type Path = { node_ids: string[]; edge_ids: string[]; length: number }
export type Kind = 'node' | 'relationship' | 'claim'
export type Graph = { nodes: Node[]; edges: Edge[]; paths?: Path[]; evidence_coverage?: { counts: Record<string, number> }[] | null }
export type Citation = { url?: string | null; title?: string | null; document_id?: string | null; source_record_id?: string | null; observation_id?: string | null; evidence_span_id?: string | null; excerpt?: string | null; page_number?: number | null; verification_status?: string | null; source_field?: string | null; start_offset?: number | null; end_offset?: number | null }
export type Evidence = { target: Node | Edge; coverage: { classification: string; direct_span_count: number; document_count: number }; citations: Citation[]; missing_references: { reference_id: string; reason: string }[] }
export type Observation = { observation_id: string; url?: string | null; retrieved_at?: string | null; values: Record<string, string[] | null> }
export type Provenance = Evidence & { observations: Observation[]; links: Edge[]; source_nodes: Node[] }
export type Finding = { finding_id: string; field: string; category: string; verification_status: string; sides: { stored_reference: { value?: string; url?: string; source_record_id?: string }; observation: Observation | null }[] }
export type Conflicts = { unresolved_findings: Finding[] }
export type Result<T> = { status: string; data: T; metadata: { elapsed_ms: number; policy: string; truncated: boolean } }
export type Profile = { entity: Node; observed_values: Record<string, string[] | null>; related: { entity: Node; relationship: Edge }[]; source_observations: Observation[]; audit: { unresolved_conflict_count: number } }
export type Search = { matches: Node[]; next_offset: number | null; window_exhausted: boolean }
export type Comparison = { missions: Profile[]; fields: Record<string, { comparison: string; by_mission: (string[] | null)[] }> }
export type Stats = { node_count: number; relationship_count: number; node_labels: Record<string, number>; relationship_partitions: Record<string, number>; engineering_claim_statuses: Record<string, number>; conflict_statuses: Record<string, number> }
export type Chat = { status: string; answer: string; context: Record<string, unknown>; citations: Record<string, Citation>; statements: { statement_id: string; text: string; classification: string; citation_ids: string[] }[]; supporting_paths: Path[]; uncertainty: string[]; clarification_options: Node[]; provider: string; latency_ms: number }
type Case = { mission: Node; failure: Node; evidence_coverage: string }
export type IntelItem = { classification: string; name?: string; score?: number; distinct_mission_support_count?: number; cases?: Case[]; documented_case?: Case; relevance_score?: number; reasons?: { reason: string; points: number }[]; derived_lessons?: { lesson: Node }[]; action?: string; lesson?: Node; acceptance_criteria?: string | null; evidence_to_record?: string; field?: string; observations?: { value: string }[]; observed_uses?: { mission: Node; technology: Node; compatible_launch_interval: string[] | null }[]; potential_impact?: string; scenario?: string; documented_trace?: { affected_subsystem: Node; historical_case: Case }; coverage?: Evidence['coverage']; verification_status?: string; unresolved_findings?: Finding[]; citations?: (Citation | { citation: Citation })[] }
export type Intelligence = { items: IntelItem[]; gaps: string[] }
export type Feature = 'patterns' | 'advisor' | 'checklist' | 'temporal' | 'technology' | 'impact' | 'uncertainty'

const root = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
let viewerToken = ''
export function setViewerToken(value: string) { viewerToken = value.trim() }
export class ApiError extends Error {
  choices: Node[]
  constructor(message: string, choices: Node[] = [], readonly status = 0) { super(message); this.choices = choices }
}
async function request<T>(route: string, params?: Record<string, string | number | string[] | undefined>, body?: object): Promise<T> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) {
    if (Array.isArray(value)) value.forEach((item) => query.append(key, item))
    else if (value !== undefined && value !== '') query.set(key, String(value))
  }
  const endpoint = new URL(root + route + (query.size ? '?' + query : ''), window.location.href)
  if (viewerToken && (endpoint.protocol !== 'https:' && !(endpoint.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(endpoint.hostname)))) {
    throw new ApiError('Workspace access tokens require an HTTPS API endpoint.')
  }
  const headers = new Headers()
  if (body) headers.set('Content-Type', 'application/json')
  if (viewerToken && route !== '/health/live') headers.set('Authorization', 'Bearer ' + viewerToken)
  let res: Response
  try {
    res = await fetch(endpoint, {
      signal: AbortSignal.timeout(30000), redirect: 'error', headers, ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}),
    })
  } catch {
    throw new ApiError('Backend unavailable. Check that the local API is running, then retry.')
  }
  const payload = await res.json().catch(() => null)
  if (!res.ok || !payload) throw new ApiError(payload?.error?.message ?? 'Backend unavailable or returned an invalid response.', payload?.error?.details?.matches, res.status)
  return payload as T
}
const id = encodeURIComponent
export const api = {
  live: () => request<{ status: string }>('/health/live'),
  ready: () => request<{ status: string; database_version?: string }>('/health/ready'),
  stats: () => request<Result<Stats>>('/dashboard/stats'),
  search: (q: string, offset = 0) => request<Result<Search>>('/missions/search', { q, offset, limit: Math.min(12, 100 - offset) }),
  profile: (entity: string) => request<Result<Profile>>('/missions/' + id(entity) + '/profile'),
  compare: (entities: string[]) => request<Result<Comparison>>('/missions/compare', undefined, { entities }),
  graph: (entity: string, depth: number, relationship_types: string[], expand = false) => request<Result<Graph>>(expand ? '/graph/neighbors' : '/graph/visualization', { entity, depth, relationship_types, limit: 65 }),
  path: (start: string, target: string, depth: number, relationship_types: string[]) => request<Result<Graph>>('/graph/paths', undefined, { start, target, depth, relationship_types, include_coverage: true }),
  evidence: (identifier: string, kind: Kind) => request<Result<Evidence>>('/evidence/' + id(identifier), { kind }),
  provenance: (identifier: string, kind: Kind) => request<Result<Provenance>>('/provenance/' + id(identifier), { kind }),
  conflicts: (identifier: string, kind: Kind) => request<Result<Conflicts>>('/conflicts/' + id(identifier), { kind }),
  chat: (question: string, context?: Chat['context']) => request<Chat>('/chat', undefined, { question, context }),
  intelligence: async (feature: Feature, input: string, other: string, option: string): Promise<Result<Intelligence>> => {
    if (feature === 'patterns') {
      const result = await request<Result<{ patterns: IntelItem[]; limitations: string[] }>>('/intelligence/patterns', { subsystem: input })
      return { ...result, data: { items: result.data.patterns, gaps: result.data.limitations } }
    }
    const route = '/intelligence/' + feature
    if (feature === 'technology') return request(route, undefined, { entities: [input, other] })
    if (feature === 'impact') return request(route, { subsystem: input, scenario: option })
    if (feature === 'uncertainty') return request(route, { identifier: input, kind: option })
    return request(route, { entity: input })
  },
}
