import { useEffect, useState } from 'react'
import { Activity, AlertCircle, ArrowUpRight, Bolt, Check, CircleHelp, Copy, Database, Gauge, LayoutDashboard, ListChecks, Play, Plus, RefreshCw, RotateCcw, Server, ShieldCheck, Workflow, X, Zap } from 'lucide-react'
import { api,errorMessage } from './api'
import { ACTIVE,canArmCrash,clock,displayStatus,num,shortId,TERMINAL } from './model'
import { useOverview,useWorkflow } from './hooks/useDashboard'
import type { CreatedRun } from './types'
import { StatusBadge } from './components/Status'
import { Pipeline,EmptyPipeline } from './components/Pipeline'
import { ActivityPanel } from './components/ActivityPanel'
import { RunHistory } from './components/RunHistory'
import { ResultPanel } from './components/ResultPanel'
import { NewWorkflow } from './components/NewWorkflow'

function initialRun(){
  const value=new URLSearchParams(window.location.search).get('run')
  return value&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)?value:null
}
function Brand(){return <div className="brand"><span className="brand-icon"><Workflow size={24} strokeWidth={2.2}/></span><span>AgentFlow<small>Workflow engine</small></span></div>}
export default function App(){
  const overview=useOverview()
  const [selected,setSelected]=useState<string|null>(initialRun)
  const [showCreate,setShowCreate]=useState(false)
  const [notice,setNotice]=useState<{text:string;tone:'success'|'error'}|null>(null)
  const [action,setAction]=useState<'crash'|'resume'|null>(null)
  const [now,setNow]=useState(Date.now())
  const [nav,setNav]=useState('overview')
  const {detail,events,stream,error,loading,refresh}=useWorkflow(selected,overview.refresh)
  const health=overview.health
  const stats=overview.metrics
  const demoEnabled=health?.demo_crash_enabled??detail?.fault_injection?.enabled??false
  useEffect(()=>{
    const timer=window.setInterval(()=>setNow(Date.now()),1000)
    return()=>window.clearInterval(timer)
  },[])
  useEffect(()=>{if(!selected&&overview.runs.length)setSelected(overview.runs[0].id)},[selected,overview.runs])
  useEffect(()=>{
    const url=new URL(window.location.href)
    if(selected)url.searchParams.set('run',selected)
    else url.searchParams.delete('run')
    window.history.replaceState(null,'',url)
  },[selected])
  useEffect(()=>{
    if(!notice||notice.tone==='error')return
    const t=window.setTimeout(()=>setNotice(null),6500)
    return()=>window.clearTimeout(t)
  },[notice])
  const selectRun=(id:string)=>{
    setSelected(id);setNotice(null);setNav('overview')
    document.getElementById('execution')?.scrollIntoView({behavior:'smooth',block:'start'})
  }
  const onCreated=(run:CreatedRun)=>{
    setSelected(run.id);setShowCreate(false);overview.refresh()
    setNotice({text:`Workflow #${shortId(run.id)} ${run.reused?'already exists':'submitted'}.`,tone:'success'})
  }
  const refreshAll=()=>{overview.refresh();refresh()}
  async function copyID(){
    if(!selected)return
    try{await navigator.clipboard.writeText(selected);setNotice({text:'Workflow ID copied.',tone:'success'})}
    catch{setNotice({text:'Could not copy the ID. Select it from the execution heading.',tone:'error'})}
  }
  async function sendAction(which:'crash'|'resume'){
    if(!selected||action)return
    const id=selected
    setAction(which);setNotice(null)
    try{
      if(which==='crash'){
        await api.crash(id)
        setNotice({text:`Crash armed for #${shortId(id)}. Resume will exit once.`,tone:'success'})
      }else{
        await api.resume(id)
        setNotice({text:`Resume requested for #${shortId(id)}. The coordinator will reclaim only eligible work.`,tone:'success'})
      }
      refreshAll()
    }catch(e){setNotice({text:errorMessage(e),tone:'error'})}
    finally{setAction(null)}
  }
  const info=detail?.fault_injection
  const resumeStatus=detail?displayStatus('resume',detail.nodes):'queued'
  const crashWaiting=info?.crash_consumed&&resumeStatus==='running'&&detail?.nodes.find(n=>n.node_key==='resume')?.attempt_count===1
  const openCreate=()=>setShowCreate(true)
  const active=detail&&ACTIVE.has(detail.status)
  const navItems=[{id:'overview',label:'Overview',icon:LayoutDashboard},{id:'workflows',label:'Workflow runs',icon:ListChecks},{id:'activity',label:'Activity',icon:Activity}]
  return <div className="shell">
    <aside className="sidebar">
      <Brand/>
      <div className="sidebar-content"><nav aria-label="Main navigation">{navItems.map(item=><a key={item.id} className={'nav-link '+(nav===item.id?'nav-active':'')} href={'#'+item.id} onClick={()=>setNav(item.id)}><item.icon size={19} strokeWidth={1.8}/>{item.label}</a>)}</nav>
        <div className="sidebar-divider"/><a className="nav-link docs-link" href="/docs" target="_blank" rel="noreferrer"><CircleHelp size={19}/> API documentation <ArrowUpRight size={13} className="nav-external"/></a>
      </div>
      <div className="sidebar-bottom"><div className="environment"><span className="env-icon"><Server size={19}/></span><div><strong>Local workspace</strong><small>PostgreSQL · Redis</small></div></div><div className="sidebar-version"><span>AgentFlow</span><span>v0.5</span></div></div>
    </aside>
    <main className="main" id="overview">
      <header className="topbar"><div className="mobile-brand"><Brand/></div><div className="breadcrumb"><span>Workspace</span><span>/</span><strong>Overview</strong></div>
      <div className="topbar-actions"><span className={'api-health '+(health?'online':overview.loaded?'offline':'connecting')}><i/>{health?'API online':overview.loaded?'API unavailable':'Connecting'}</span>
        <button className="icon-btn refresh-btn" onClick={refreshAll} title="Refresh dashboard" aria-label="Refresh dashboard"><RefreshCw size={18}/></button></div></header>
      <div className="page-content">
        <div className="page-heading"><div><h1>Workflow monitor</h1><p>Monitor agent execution, checkpointing and failure recovery.</p></div><button className="btn primary new-btn" onClick={openCreate}><Plus size={19}/> New workflow</button></div>
        {overview.error&&<div className="banner error-banner" role="alert"><AlertCircle size={18}/><span><strong>Backend connection issue.</strong> {overview.error} {overview.lastUpdated?'Showing last successful data.':''}</span><button className="text-btn" onClick={refreshAll}>Retry</button></div>}
        {notice&&<div className={'banner notice-'+notice.tone} role={notice.tone==='error'?'alert':'status'}>{notice.tone==='success'?<Check size={18}/>:<AlertCircle size={18}/>}<span>{notice.text}</span><button className="icon-btn" aria-label="Dismiss notification" onClick={()=>setNotice(null)}><X size={16}/></button></div>}
        <section className="kpis" aria-label="Workflow key performance indicators">
          <article className="kpi"><div className="kpi-heading"><span>Active tasks</span><span className="kpi-icon active"><Activity size={19}/></span></div><strong className="kpi-number" data-testid="active-tasks">{num(stats?.active_tasks)}</strong><div className="kpi-foot"><span className="tiny-dot purple"/>Queued, running & recovering</div></article>
          <article className="kpi"><div className="kpi-heading"><span>Success rate</span><span className="kpi-icon success"><ShieldCheck size={20}/></span></div><strong className="kpi-number" data-testid="success-rate">{stats?.success_rate!=null?num(stats.success_rate,2)+'%':'—'}</strong><div className="kpi-foot"><span className="tiny-dot green-dot"/>{stats?stats.completed+' completed · '+stats.failed+' failed':'Completed / terminal runs'}</div></article>
          <article className="kpi"><div className="kpi-heading"><span>Recovered tasks</span><span className="kpi-icon recovered"><RotateCcw size={19}/></span></div><strong className="kpi-number" data-testid="recovered-tasks">{num(stats?.recovered_tasks)}</strong><div className="kpi-foot"><span className="tiny-dot amber"/>Completed after recovery</div></article>
        </section>
        <div className="execution-grid" id="execution">
          <section className="panel execution-panel" aria-label="Selected workflow execution">
            <div className="panel-header execution-header"><div><h2><Workflow size={20}/> Workflow execution</h2><div className="run-title">{selected?<><span className="mono" title={selected}>Run #{shortId(selected)}</span><button className="copy-btn" aria-label="Copy workflow ID" title="Copy workflow ID" onClick={copyID}><Copy size={14}/></button>{detail&&<StatusBadge status={detail.status}/>}</>:<span>Select or start a workflow</span>}</div></div>
              {detail&&<div className="epoch-badge"><Database size={14}/> Epoch <strong>{detail.execution_epoch}</strong></div>}</div>
            {error&&<div className="inline-error detail-error" role="alert">{error} <button className="text-btn" onClick={refresh}>Retry</button></div>}
            {detail?<><div className="task-summary"><p>{detail.user_input}</p><div className="execution-controls"><button className="btn danger-outline" disabled={!canArmCrash(detail,demoEnabled)||Boolean(action)} onClick={()=>void sendAction('crash')} title={!demoEnabled?'Fault injection disabled':undefined}><Bolt size={16}/>{action==='crash'?'Arming…':info?.crash_armed?'Crash armed':'Simulate crash'}</button>
              <button className="btn secondary" disabled={!active||Boolean(action)} onClick={()=>void sendAction('resume')}><Play size={15}/>{action==='resume'?'Requesting…':'Resume'}</button></div></div>
            {(info?.crash_armed||crashWaiting||detail.status==='recovering'||detail.recovery_count>0)&&<div className={'recovery-notice '+(detail.status==='completed'?'resolved':'')}>
              <RotateCcw size={17}/><span>{detail.status==='completed'&&detail.recovery_count>0?'Recovered successfully from persisted execution state.':crashWaiting?'Crash path activated. The worker exits before commit; recovery is automatic.':info?.crash_armed?'Crash armed. Resume worker will exit before its checkpoint.':detail.status==='recovering'?'Recovering interrupted work from the PostgreSQL checkpoint.':`${detail.recovery_count} recovery attempt(s) recorded.`}</span></div>}
            {detail.error_message&&TERMINAL.has(detail.status)&&detail.status!=='completed'&&<div className="inline-error detail-error">{detail.error_message}</div>}
            <Pipeline detail={detail} now={now}/></>:<EmptyPipeline loading={loading&&Boolean(selected)} onCreate={openCreate}/>}
          </section>
          <ActivityPanel key={selected||'none'} selected={Boolean(selected)} events={events} stream={stream} onRefresh={refresh}/>
        </div>
        {detail&&detail.result&&<ResultPanel detail={detail}/>}
        <section className="metrics-strip" aria-label="Measured execution metrics">
          <div className="metrics-label"><Gauge size={20}/><strong>Execution metrics</strong></div>
          <div><span>Avg. attempt latency</span><strong>{stats?.avg_attempt_latency_ms!=null?num(stats.avg_attempt_latency_ms)+' ms':'—'}</strong></div>
          <div><span>Measured attempts</span><strong>{num(stats?.measured_attempts)}</strong></div>
          <div><span>LLM tokens</span><strong>{num(stats?.measured_tokens)}</strong></div>
          <div><span>Estimated cost</span><strong>{stats?.measured_cost_usd!=null?'$'+num(stats.measured_cost_usd,6):'—'}</strong></div>
        </section>
        <RunHistory runs={overview.runs} selected={selected} loaded={overview.loaded} now={now} onSelect={selectRun} onCreate={openCreate} hasMore={overview.hasMore} loadMore={overview.loadMore}/>
        <footer><span><Database size={14}/> PostgreSQL-backed execution state</span><span>{overview.lastUpdated?'Last refreshed '+clock(new Date(overview.lastUpdated).toISOString()):'Waiting for API'}</span></footer>
      </div>
    </main>
    {showCreate&&<NewWorkflow demoEnabled={demoEnabled} liveConfigured={health?.live_configured??false} model={health?.llm_model??"Gemini"} onClose={()=>setShowCreate(false)} onCreated={onCreated}/>}
  </div>
}
