import { ArrowDown, ChevronRight, ListChecks, Search } from 'lucide-react'
import { useState } from 'react'
import type { RunSummary } from '../types'
import { duration, shortId, when } from '../model'
import { StatusBadge } from './Status'

export function RunHistory({runs,selected,loaded,now,onSelect,onCreate,hasMore,loadMore}:{runs:RunSummary[];selected:string|null;loaded:boolean;now:number;onSelect:(id:string)=>void;onCreate:()=>void;hasMore:boolean;loadMore:()=>void}) {
  const [query,setQuery]=useState('')
  const [filter,setFilter]=useState('all')
  const filtered=runs.filter(run=>(filter==='all'||run.status===filter)&&[run.id,run.status,run.user_input].some(s=>s.toLowerCase().includes(query.trim().toLowerCase())))
  return <section className="panel run-history" id="workflows">
    <div className="panel-header history-header"><div><h2><ListChecks size={19}/> Workflow runs</h2><p>Browse recent executions and recovery history</p></div>
      <div className="history-tools"><label className="search-box"><Search size={17}/><input aria-label="Search workflow runs" placeholder="Search runs…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
      <select aria-label="Filter workflow status" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All statuses</option>{['queued','running','recovering','completed','failed','cancelled'].map(s=><option value={s} key={s}>{s[0].toUpperCase()+s.slice(1)}</option>)}</select></div>
    </div>
    <div className="table-scroll"><table className="runs-table"><thead><tr><th>Workflow</th><th>Status</th><th>Started <ArrowDown size={13}/></th><th>Duration</th><th>Recoveries</th><th><span className="sr-only">Open</span></th></tr></thead>
      <tbody>{filtered.map(run=><tr key={run.id} className={selected===run.id?'selected-row':''}>
        <td><button className="run-select" aria-pressed={selected===run.id} onClick={()=>onSelect(run.id)}><span className="run-mini"><ListChecks size={18}/></span><span><strong>{run.mode==="live"?"Live internship workflow":"Demo internship workflow"}</strong><span className="mono">#{shortId(run.id)}</span></span></button></td>
        <td><StatusBadge status={run.status}/></td><td>{when(run.started_at||run.created_at)}</td><td>{duration(run.started_at,run.completed_at,now)}</td><td><span className={run.recovery_count?'recovery-num':''}>{run.recovery_count}</span></td>
        <td><button className="icon-btn" aria-label={`Select workflow ${shortId(run.id)}`} onClick={()=>onSelect(run.id)}><ChevronRight size={18}/></button></td>
      </tr>)}</tbody></table>
    {!filtered.length&&<div className="history-empty"><strong>{!loaded?'Loading workflow runs…':runs.length?'No matching runs':'No workflows yet'}</strong><p>{runs.length?'Try another search or status filter.':'New runs will appear here once submitted.'}</p>{loaded&&!runs.length&&<button className="text-btn" onClick={onCreate}>Create first workflow</button>}</div>}</div>
    <div className="table-footer"><span>{filtered.length} of {runs.length} loaded runs</span>{hasMore&&<button className="text-btn" onClick={loadMore}>Load more</button>}</div>
  </section>
}
