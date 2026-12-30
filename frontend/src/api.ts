import type { CandidateProfile, CreatedRun, Health, Metrics, RunDetail, RunSummary } from './types'

export const DEMO_TASK = 'Find 100 relevant internships, analyze job descriptions, shortlist suitable jobs, and generate tailored resumes.'
const API = import.meta.env.VITE_API_BASE?.replace(/\/$/, '') || ''
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); this.name = 'ApiError' }
}
async function request<T>(path: string, options: RequestInit = {}, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController()
  const abort = () => controller.abort(signal?.reason)
  if (signal?.aborted) abort()
  else signal?.addEventListener('abort', abort, { once: true })
  const timeout = window.setTimeout(() => controller.abort(new Error('Request timed out')), 12000)
  try {
    const response = await fetch(API + path, { ...options, signal: controller.signal })
    if (!response.ok) {
      let message = `Request failed (HTTP ${response.status})`
      try {
        const body = await response.json()
        if (typeof body.detail === 'string') message = body.detail
        else if (Array.isArray(body.detail)) message = body.detail.map((item: {msg?: string}) => item.msg || 'Invalid input').join('; ')
      } catch { /* Preserve HTTP status if response isn't JSON. */ }
      throw new ApiError(response.status, message)
    }
    return await response.json() as T
  } finally {
    window.clearTimeout(timeout)
    signal?.removeEventListener('abort', abort)
  }
}
const runPath = (id: string) => '/api/v1/workflows/' + encodeURIComponent(id)
export const api = {
  list: (signal?: AbortSignal, limit = 20, offset = 0) =>
    request<{items: RunSummary[]; limit: number; offset: number}>(`/api/v1/workflows?limit=${limit}&offset=${offset}`, {}, signal),
  metrics: (signal?: AbortSignal) => request<Metrics>('/api/v1/metrics', {}, signal),
  health: (signal?: AbortSignal) => request<Health>('/health/ready', {}, signal),
  detail: (id: string, signal?: AbortSignal) => request<RunDetail>(runPath(id), {}, signal),
  create: (crash: boolean, key: string, live?: {profile:CandidateProfile;consent_to_llm:boolean}) => request<CreatedRun>('/api/v1/workflows', {
    method: 'POST', headers: {'Content-Type': 'application/json', 'Idempotency-Key': key},
    body: JSON.stringify({task: DEMO_TASK, crash_on_resume: crash, ...(live ? {mode:"live",...live} : {})}),
  }),
  crash: (id: string) => request<{id: string; crash_armed: boolean}>(runPath(id) + '/simulate-crash', {method: 'POST'}),
  resume: (id: string) => request<{id: string; status: string; resume_requested?: boolean}>(runPath(id) + '/resume', {method: 'POST'}),
  events: (id: string, after=0) => API + runPath(id) + '/events?after='+after,
}
export function errorMessage(error: unknown) {
  if (error instanceof ApiError) return error.message
  if (error instanceof DOMException && error.name === 'AbortError') return 'The request was cancelled.'
  return 'Could not reach AgentFlow. Check the API and try again.'
}
