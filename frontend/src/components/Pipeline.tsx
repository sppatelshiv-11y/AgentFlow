import { Braces, CheckCircle2, ChevronDown, ClipboardList, Database, FileText, Layers3, Search, ShieldCheck, Sparkles, Workflow } from 'lucide-react'
import type { RunDetail } from '../types'
import { completedStages, displayStatus, duration, SHARDS, STAGES, stageName, when } from '../model'
import { StatusBadge } from './Status'

const ICONS = {planner:ClipboardList,search:Search,analysis:Layers3,resume:FileText,evaluation:ShieldCheck}
export function Pipeline({detail,now}:{detail:RunDetail;now:number}) {
  const count=completedStages(detail.nodes)
  const last=detail.checkpoints.at(-1)
  return <>
    <div className="run-facts">
      <div><span>Duration</span><strong>{duration(detail.started_at,detail.completed_at,now)}</strong></div>
      <div><span>Checkpoints</span><strong>{detail.checkpoints.length}<small> saved</small></strong></div>
      <div><span>Recovery count</span><strong>{detail.recovery_count}</strong></div>
    </div>
    <div className="pipeline-progress">
      <span>Execution progress</span><strong>{count} of {STAGES.length} stages</strong>
      <div className="progress-track" role="progressbar" aria-label="Completed workflow stages" aria-valuenow={count} aria-valuemin={0} aria-valuemax={STAGES.length}>
        {STAGES.map(s=><span key={s.key} className={'segment '+displayStatus(s.key,detail.nodes)}/>)}
      </div>
    </div>
    <div className="stage-list" aria-label="Agent execution status">
      {STAGES.map(s=>{
        const status=displayStatus(s.key,detail.nodes), node=detail.nodes.find(n=>n.node_key===s.key)
        const Icon=ICONS[s.key], shards=detail.nodes.filter(n=>SHARDS.includes(n.node_key))
        const finished=shards.filter(n=>n.status==='completed').length
        const attempt=node?.attempt_count??0
        return <div className="stage" key={s.key} data-stage={s.key} data-status={status}>
          <div className={'stage-icon '+status}><Icon size={19} strokeWidth={1.8}/></div>
          <div className="stage-copy">
            <strong>{s.name}</strong>
            <span>{s.key==='search'&&shards.length? `${finished}/3 batches complete · merge ${node?.status??'queued'}`:s.description}</span>
            {s.key==='search'&&shards.length>0&&<div className="shards" aria-label="Parallel search batches">{SHARDS.map((key,i)=>{
              const shard=shards.find(n=>n.node_key===key);return <span key={key} className={'shard '+(shard?.status||'queued')} title={`Batch ${'ABC'[i]}: ${shard?.status||'queued'}`}>{'ABC'[i]} {shard?.status==='completed'?'✓':shard?.status==='running'?'·':'–'}</span>
            })}</div>}
          </div>
          <div className="stage-attempt"><span>Attempts</span><strong>{attempt}</strong></div>
          <StatusBadge status={status}/>
        </div>
      })}
    </div>
    <div className="checkpoint-strip">
      <div className="checkpoint-icon"><Database size={19}/></div>
      <div className="checkpoint-copy"><strong>{last?`Checkpoint #${last.id} persisted`:'No checkpoint committed yet'}</strong>
        <span>{last?`${stageName(last.node_key)} · ${when(last.created_at)}`:'Completed agent outputs will be saved to PostgreSQL.'}</span></div>
      {last?<CheckCircle2 size={19} className="green"/>:<Database size={17} className="muted"/>}
    </div>
    <details className="checkpoint-details">
      <summary><span><Braces size={16}/> Checkpoint & attempt history</span><ChevronDown size={16}/></summary>
      {detail.checkpoints.length===0?<p className="muted detail-empty">No checkpoints yet.</p>:<div className="table-scroll compact"><table><thead><tr><th>Checkpoint</th><th>Node</th><th>Epoch</th><th>Saved</th></tr></thead>
        <tbody>{[...detail.checkpoints].reverse().map(c=><tr key={c.id}><td className="mono">#{c.id}</td><td>{stageName(c.node_key)}</td><td>{c.execution_epoch}</td><td>{when(c.created_at)}</td></tr>)}</tbody></table></div>}
      {detail.attempts.length>0&&<div className="table-scroll compact attempt-table"><table><thead><tr><th>Node</th><th>Attempt</th><th>Result</th><th>Worker</th></tr></thead>
        <tbody>{[...detail.attempts].reverse().map(a=><tr key={a.node_key+a.attempt_no}><td>{stageName(a.node_key)}</td><td>{a.attempt_no}</td><td className={'attempt-'+a.status}>{a.status}</td><td className="mono worker-text" title={a.worker_id}>{a.worker_id}</td></tr>)}</tbody></table></div>}
    </details>
  </>
}
export function EmptyPipeline({loading,onCreate}:{loading:boolean;onCreate:()=>void}) {
  return <div className="empty-pipeline"><div className="empty-symbol"><Workflow size={34} strokeWidth={1.5}/></div>
    <h3>{loading?'Loading workflow…':'No workflow selected'}</h3>
    <p>{loading?'Reading persistent execution state.':'Start the internship demo or select a recent run to monitor agents and checkpoints.'}</p>
    {!loading&&<button className="btn primary" onClick={onCreate}><Sparkles size={16}/> Start a workflow</button>}
    </div>
}
