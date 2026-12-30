import type { RunDetail, RunNode, Status, WorkflowEvent } from './types'
export const STAGES = [
  {key: 'planner', name: 'Planner Agent', description: 'Task decomposition & dependency graph'},
  {key: 'search', name: 'Research Agent', description: 'Three parallel internship search batches'},
  {key: 'analysis', name: 'Analysis Agent', description: 'Evaluate eligibility & shortlist'},
  {key: 'resume', name: 'Resume Agent', description: 'Generate grounded, tailored resumes'},
  {key: 'evaluation', name: 'Evaluation Agent', description: 'Measure accuracy, latency & usage'},
] as const
export const SHARDS = ['search.a','search.b','search.c']
export const TERMINAL = new Set<Status>(['completed','failed','cancelled'])
export const ACTIVE = new Set<Status>(['queued','running','recovering'])
export const EVENT_TYPES = ['workflow.queued','workflow.running','workflow.recovering','workflow.crash_armed','node.running','node.compute_started','node.crash_point','node.completed','node.retry_scheduled','node.interrupted','node.fault_injected','node.failed','workflow.completed','workflow.failed']
export function displayStatus(key: string, nodes: RunNode[]): Status {
  const own = nodes.find(n => n.node_key === key)
  if (key !== 'search') return own?.status || 'queued'
  if (own?.status === 'completed' || own?.status === 'failed') return own.status
  const shards = nodes.filter(n => SHARDS.includes(n.node_key))
  if (shards.some(n => n.status === 'failed')) return 'failed'
  if (own?.status === 'cancelled') return 'cancelled'
  if (own?.status === 'recovering' || shards.some(n => n.status === 'recovering')) return 'recovering'
  if (own?.status === 'running' || shards.some(n => ['running','completed'].includes(n.status))) return 'running'
  if (shards.some(n => n.status === 'cancelled')) return 'cancelled'
  return own?.status || 'queued'
}
export function completedStages(nodes: RunNode[]) {
  return STAGES.filter(stage => displayStatus(stage.key, nodes) === 'completed').length
}
export function mergeEvents(previous: WorkflowEvent[], next: WorkflowEvent, cap = 200) {
  if (previous.some(event => event.event_seq === next.event_seq)) return previous
  return [...previous, next].sort((a,b) => a.event_seq-b.event_seq).slice(-cap)
}
export function canArmCrash(detail: RunDetail | null, demoEnabled: boolean) {
  if (!detail || detail.mode==="live" || !demoEnabled || TERMINAL.has(detail.status) || detail.fault_injection?.crash_armed || detail.fault_injection?.crash_consumed) return false
  return displayStatus('resume', detail.nodes) === 'queued'
}
export const shortId = (id: string) => id.slice(0,8)
export const stageName = (key: string | null) => key ? STAGES.find(s => s.key === key)?.name || (SHARDS.includes(key) ? 'Search batch ' + key.slice(-1).toUpperCase() : key) : 'Workflow'
export const when = (date: string | null | undefined) => date ? new Date(date).toLocaleString(undefined, {day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}) : '—'
export const clock = (date: string) => new Date(date).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})
export function duration(start: string | null | undefined, end?: string | null, now = Date.now()) {
  if (!start) return '—'
  const ms = Math.max(0,(end ? new Date(end).getTime() : now) - new Date(start).getTime())
  const seconds = Math.floor(ms/1000)
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds/60)}m ${seconds%60}s`
  return `${Math.floor(seconds/3600)}h ${Math.floor(seconds/60)%60}m`
}
export function num(value: number | string | null | undefined, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—'
  return Number(value).toLocaleString(undefined,{maximumFractionDigits:digits})
}
export function describeEvent(e: WorkflowEvent): {title: string; body: string; tone: string} {
  const name = stageName(e.node_key), attempt = e.payload.attempt
  switch (e.event_type) {
    case 'workflow.queued': return {title:'Workflow queued',body:'Execution request persisted',tone:'queued'}
    case 'workflow.running': return {title:'Workflow running',body:'Coordinator acquired execution',tone:'running'}
    case 'workflow.recovering': return {title:'Recovery started',body:`Execution epoch ${e.payload.epoch ?? '—'} · checkpoint resume`,tone:'recovering'}
    case 'workflow.crash_armed': return {title:'Crash simulation armed',body:'Resume worker will exit once',tone:'recovering'}
    case 'node.running': return {title:`${name} started`,body:`Attempt ${attempt ?? '—'}`,tone:'running'}
    case 'node.compute_started': return {title:`${name} executing`,body:`Compute entry · attempt ${attempt ?? '—'}`,tone:'running'}
    case 'node.crash_point': return {title:`${name}: crash point reached`,body:`${e.payload.drafts_prepared ?? '—'} in-memory draft(s) · before commit`,tone:'recovering'}
    case 'node.completed': return {title:`${name} completed`,body:`Checkpoint #${e.payload.checkpoint_id ?? '—'} · ${num(e.payload.latency_ms as number)} ms`,tone:'completed'}
    case 'node.retry_scheduled': return {title:`${name} retry scheduled`,body:`Backoff ${num(e.payload.delay_seconds as number,1)}s · attempt ${attempt ?? '—'}`,tone:'recovering'}
    case 'node.interrupted': return {title:`${name} interrupted`,body:`Attempt ${attempt ?? '—'} · worker lease expired`,tone:'recovering'}
    case 'node.fault_injected': return {title:`${name}: ${e.payload.fault === 'crash' ? 'worker loss injected' : 'temporary fault injected'}`,body:'Development fault injection',tone:'recovering'}
    case 'node.failed': return {title:`${name} failed`,body:String(e.payload.error_code ?? 'Execution failed'),tone:'failed'}
    case 'workflow.completed': return {title:'Workflow completed',body:`${e.payload.unique_jobs ?? '—'} jobs · ${e.payload.resume_count ?? '—'} resumes`,tone:'completed'}
    case 'workflow.failed': return {title:'Workflow failed',body:String(e.payload.error_code ?? 'Execution failed'),tone:'failed'}
    default: return {title:e.event_type,body:name,tone:'queued'}
  }
}
