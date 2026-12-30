import { Activity, CheckCircle2, Circle, CircleAlert, Clock3, Radio, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { clock, describeEvent } from '../model'
import type { StreamState, WorkflowEvent } from '../types'
const tones={completed:CheckCircle2,running:Radio,recovering:RotateCcw,failed:CircleAlert,queued:Circle}
export function ActivityPanel({events,stream,selected,onRefresh}:{events:WorkflowEvent[];stream:StreamState;selected:boolean;onRefresh:()=>void}) {
  const [expanded,setExpanded]=useState(false)
  const shown=[...events].reverse().slice(0,expanded?200:8)
  return <section className="panel activity-panel" id="activity" aria-label="Live execution events">
    <div className="panel-header activity-header"><div><h2><Activity size={19}/> Live activity</h2><p>Durable execution events</p></div>
      <span className={'stream-label '+stream}><i/>{stream==='live'?'Live':stream==='reconnecting'?'Reconnecting':stream==='connecting'?'Connecting':'Idle'}</span></div>
    {!events.length?<div className="activity-empty"><Clock3 size={27}/><strong>{selected?'Waiting for events':'No events yet'}</strong><p>{selected?'Events will appear as the workflow runs.':'Select a workflow to view its event history.'}</p>{stream==='reconnecting'&&<button className="text-btn" onClick={onRefresh}>Refresh detail</button>}</div>:
    <div className={'event-list '+(expanded?'expanded':'')} data-testid="event-list">
      {shown.map(event=>{
        const text=describeEvent(event), Icon=tones[text.tone as keyof typeof tones]||Circle
        return <article className="event-row" key={event.event_seq} data-event={event.event_type}>
          <div className={'event-icon '+text.tone}><Icon size={15}/></div>
          <div className="event-body"><strong>{text.title}</strong><p>{text.body}</p><time dateTime={event.created_at}>{clock(event.created_at)} · #{event.event_seq}</time></div>
        </article>
      })}
    </div>}
    <div className="event-footer"><span>{events.length? `${events.length} events loaded`:'Waiting for workflow'}</span>{events.length>8&&<button className="text-btn" onClick={()=>setExpanded(x=>!x)}>{expanded?'Show less':'View all events'}</button>}</div>
  </section>
}
