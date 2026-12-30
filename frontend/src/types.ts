export type Status = 'queued' | 'running' | 'recovering' | 'completed' | 'failed' | 'cancelled'
export type StreamState = 'idle' | 'connecting' | 'live' | 'reconnecting'
export interface RunSummary {
  id: string
  mode?: 'demo' | 'live'
  user_input: string
  status: Status
  recovery_count: number
  created_at: string
  started_at: string | null
  completed_at: string | null
}
export interface RunNode {
  node_key: string
  agent: string
  status: Status
  attempt_count: number
  max_attempts: number
  next_retry_at: string | null
  started_at: string | null
  completed_at: string | null
  updated_at: string
}
export interface Checkpoint {
  id: number
  node_key: string
  execution_epoch: number
  created_at: string
}
export interface Attempt {
  node_key: string
  attempt_no: number
  status: 'running' | 'completed' | 'failed' | 'interrupted' | 'abandoned'
  worker_id: string
  execution_epoch: number
  started_at: string
  finished_at: string | null
  error_code: string | null
}
export interface AttemptMetric {
  node_key: string
  attempt_no: number
  latency_ms: number | null
  total_tokens: number | null
  estimated_cost_usd: number | string | null
  accuracy_score: number | string | null
  sample_count: number | null
}
export interface ShortlistedJob {
  id: string; company: string; title: string; matched_skills: string[]; score: number; location: string; url?:string; reason?:string; paid?:string; eligible?:string
}
export interface Resume {
  job_id: string; target_title: string; company: string; name: string; graduation_year: number
  skills: string[]; projects: string[]; summary: string; url?:string
}
export interface Evaluation {
  accuracy_score: number | null
  sample_count: number | null
  grounded_resumes: number
  resume_count: number
  accuracy_method: string
  prompt_tokens: number | null
  completion_tokens: number | null
  estimated_cost_usd: number | null
  target_reached?:boolean; source_successes?:number; source_count?:number; analyzed_count?:number
}
export interface CandidateProfile { name:string; graduation_year:number; skills:string[]; projects:string[]; locations:string[] }
export interface LiveJob {id:string;company:string;title:string;location:string;description:string;url:string;source:string;posting_date:string|null}
export interface SourceStatus {board:string;status:string;count:number;error?:string}
export interface JobJudgment {id:string;suitable:boolean;score:number;eligible:string;paid:string;reason:string}
export interface Result {
  jobs?:LiveJob[];sources?:SourceStatus[];judgments?:JobJudgment[];discovered_count?:number
  provider: string; unique_jobs: number; shortlist: ShortlistedJob[]; resumes: Resume[]; evaluation: Evaluation
}
export interface FaultInjection { enabled: boolean; crash_armed: boolean; crash_consumed: boolean }
export interface RunDetail extends RunSummary {
  execution_epoch: number
  event_cursor: number
  updated_at: string
  nodes: RunNode[]
  checkpoints: Checkpoint[]
  attempts: Attempt[]
  metrics: AttemptMetric[]
  result: Result | null
  error_code: string | null
  error_message: string | null
  fault_injection?: FaultInjection
}
export interface Metrics {
  active_tasks: number; completed: number; failed: number; recovered_tasks: number
  success_rate: number | null; measured_attempts: number; measured_tokens: number | null
  measured_cost_usd: number | string | null; avg_attempt_latency_ms: number | string | null
}
export interface WorkflowEvent {
  workflow_id: string; event_seq: number; event_type: string
  node_key: string | null; payload: Record<string, unknown>; created_at: string
}
export interface Health { status: 'ready'; demo_crash_enabled?: boolean; live_configured?:boolean; llm_model?:string; engine_version?:string; demo_timing?: {fixture_delay_seconds:number;node_lease_seconds:number;dispatcher_interval_seconds:number} }
export interface CreatedRun { id: string; status: Status; reused: boolean }
