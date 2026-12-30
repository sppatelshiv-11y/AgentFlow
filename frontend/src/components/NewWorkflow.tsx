import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, ArrowRight, Play, X } from 'lucide-react'
import { api, DEMO_TASK, errorMessage } from '../api'
import type { CreatedRun } from '../types'

const split=(value:string)=>[...new Set(value.split(/[,\n]/).map(x=>x.trim()).filter(Boolean))]
const lines=(value:string)=>value.split('\n').map(x=>x.trim()).filter(Boolean)

export function NewWorkflow({demoEnabled,liveConfigured,model,onClose,onCreated}:{demoEnabled:boolean;liveConfigured:boolean;model:string;onClose:()=>void;onCreated:(run:CreatedRun)=>void}) {
  const ref=useRef<HTMLDialogElement>(null)
  const keyRef=useRef<{body:string;key:string}|null>(null)
  const busy=useRef(false)
  const [mode,setMode]=useState<'demo'|'live'>('demo')
  const [crash,setCrash]=useState(false)
  const [consent,setConsent]=useState(false)
  const [name,setName]=useState('')
  const [year,setYear]=useState('2028')
  const [skills,setSkills]=useState('')
  const [projects,setProjects]=useState('')
  const [locations,setLocations]=useState('India, Remote, Bengaluru, Hyderabad, Pune, Delhi NCR, Mumbai, Chennai')
  const [pending,setPending]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{
    const dialog=ref.current
    dialog?.showModal()
    return ()=>{dialog?.close()}
  },[])
  async function submit(){
    if(busy.current)return
    const live=mode==='live'?{profile:{name:name.trim(),graduation_year:Number(year),skills:split(skills),projects:lines(projects),locations:split(locations)},consent_to_llm:consent}:undefined
    if(live&&(!liveConfigured||!consent||!live.profile.name||!live.profile.skills.length||!live.profile.projects.length||!live.profile.locations.length)){setError('Configure Gemini, enter your own profile, and confirm data sharing.');return}
    const body=JSON.stringify({crash:mode==='demo'&&crash,live})
    if(!keyRef.current||keyRef.current.body!==body)keyRef.current={body,key:crypto.randomUUID()}
    busy.current=true;setPending(true);setError('')
    try{const run=await api.create(mode==='demo'&&crash,keyRef.current.key,live);onCreated(run)}
    catch(e){setError(errorMessage(e));setPending(false);busy.current=false}
  }
  return <dialog ref={ref} className="new-dialog" aria-labelledby="new-workflow-title" onCancel={e=>{e.preventDefault();if(!busy.current)onClose()}}>
    <div className="dialog-header"><div className="dialog-icon"><Play size={23}/></div><button aria-label="Close new workflow" className="icon-btn" disabled={pending} onClick={onClose}><X size={21}/></button></div>
    <h2 id="new-workflow-title">New workflow</h2><p className="dialog-sub">Choose an internship workflow.</p>
    <form onSubmit={e=>{e.preventDefault();void submit()}}>
      <label className="field-label" htmlFor="mode">Execution mode</label>
      <select id="mode" value={mode} disabled={pending} onChange={e=>{setMode(e.target.value as 'demo'|'live');setError('')}}>
        <option value="demo">Demo · offline fixtures</option><option value="live">Live · actual job boards + Gemini</option>
      </select>
      <label className="field-label" htmlFor="workflow-task">Task</label><textarea id="workflow-task" readOnly value={DEMO_TASK} rows={3}/>
      {mode==='demo'?<>
        <p className="form-hint">Runs against 100 synthetic internship records and the default demo profile.</p>
        <label className={'fault-option '+(!demoEnabled?'disabled':'')}><input type="checkbox" checked={crash} disabled={!demoEnabled||pending} onChange={e=>setCrash(e.target.checked)}/>
        <div><strong><AlertTriangle size={16}/> Simulate a Resume worker crash</strong><span>{demoEnabled?'Terminate the worker once before its Resume checkpoint; recovery is automatic.':'Fault simulation is disabled by the backend configuration.'}</span></div></label>
      </>:<>
        {!liveConfigured&&<div className="inline-error">Gemini not configured. Set GEMINI_API_KEY in .env and recreate the backend containers.</div>}
        <p className="form-hint">Searches public employer boards (target: up to 100 postings). Model: {model}. Results can be fewer depending on available roles. No applications are submitted.</p>
        <label className="field-label" htmlFor="candidate-name">Your name</label><input id="candidate-name" value={name} required maxLength={120} disabled={pending} onChange={e=>setName(e.target.value)} placeholder="Your full name"/>
        <label className="field-label" htmlFor="graduation">Graduation year</label><input id="graduation" type="number" min="2020" max="2040" value={year} required disabled={pending} onChange={e=>setYear(e.target.value)}/>
        <label className="field-label" htmlFor="skills">Skills (comma-separated)</label><textarea id="skills" value={skills} required rows={2} disabled={pending} onChange={e=>setSkills(e.target.value)} placeholder="Python, FastAPI, React, SQL, Docker"/>
        <label className="field-label" htmlFor="facts">Education, experience & projects (one confirmed fact per line)</label><textarea id="facts" value={projects} required rows={5} disabled={pending} onChange={e=>setProjects(e.target.value)} placeholder="Built a FastAPI backend…"/>
        <label className="field-label" htmlFor="locations">Preferred locations</label><textarea id="locations" required rows={2} value={locations} disabled={pending} onChange={e=>setLocations(e.target.value)}/>
        <label className="fault-option live-consent"><input type="checkbox" checked={consent} disabled={pending} onChange={e=>setConsent(e.target.checked)}/><div><strong>Send candidate facts and job descriptions to Gemini</strong><span>Name stays local. Avoid including contact details or confidential data in facts. API charges or quotas may apply.</span></div></label>
      </>}
      {error&&<div className="inline-error" role="alert">{error} Retrying unchanged input reuses the same request key.</div>}
      <div className="dialog-actions"><button type="button" className="btn secondary" disabled={pending} onClick={onClose}>Cancel</button><button className="btn primary" type="submit" disabled={pending||(mode==='live'&&(!liveConfigured||!consent))}>{pending?'Submitting…':'Start workflow'}<ArrowRight size={17}/></button></div>
    </form>
  </dialog>
}
