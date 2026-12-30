import { useCallback, useEffect, useRef, useState } from 'react'
import { api, errorMessage } from '../api'
import { EVENT_TYPES, mergeEvents } from '../model'
import type { Health, Metrics, RunDetail, RunSummary, StreamState, WorkflowEvent } from '../types'

export function useOverview() {
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [error,setError] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [lastUpdated,setLastUpdated] = useState<number | null>(null)
  const refreshRef = useRef<() => void>(()=>{})
  const [limit, setLimit] = useState(20)
  const [hasMore, setHasMore] = useState(false)
  useEffect(()=>{
    let active=true, inFlight=false, again=false
    const ctl=new AbortController()
    async function refresh() {
      if (!active) return
      if (inFlight) { again=true; return }
      inFlight=true
      try {
        const [list, stats, ready]=await Promise.allSettled([api.list(ctl.signal,limit),api.metrics(ctl.signal),api.health(ctl.signal)])
        if (!active) return
        if (list.status==='fulfilled') {setRuns(list.value.items); setHasMore(limit<100&&list.value.items.length===limit)}
        if (stats.status==='fulfilled') setMetrics(stats.value)
        setHealth(ready.status==='fulfilled'?ready.value:null)
        if (list.status==='fulfilled'&&stats.status==='fulfilled') setLastUpdated(Date.now())
        const failure = [list,stats,ready].find(r=>r.status==='rejected')
        setError(failure && failure.status==='rejected'?errorMessage(failure.reason):'')
        setLoaded(true)
      } finally {
        inFlight=false
        if (active && again) { again=false; void refresh() }
      }
    }
    refreshRef.current=()=>void refresh()
    void refresh()
    const timer=window.setInterval(()=>void refresh(),3500)
    return ()=>{active=false;ctl.abort();window.clearInterval(timer);refreshRef.current=()=>{}}
  },[limit])
  return {runs,metrics,health,error,loaded,lastUpdated,hasMore,loadMore:()=>setLimit(n=>Math.min(n+20,100)),
    refresh:useCallback(()=>refreshRef.current(),[])}
}
export function useWorkflow(id: string | null, onChange: ()=>void) {
  const [detail, setDetail] = useState<RunDetail|null>(null)
  const [events, setEvents] = useState<WorkflowEvent[]>([])
  const [stream, setStream] = useState<StreamState>('idle')
  const [error, setError] = useState('')
  const [loading,setLoading]=useState(false)
  const refreshRef=useRef<()=>void>(()=>{})
  const changeRef=useRef(onChange)
  changeRef.current=onChange
  useEffect(()=>{
    setDetail(null);setEvents([]);setError('');setLoading(Boolean(id));setStream(id?'connecting':'idle')
    if (!id) { refreshRef.current=()=>{}; return }
    const wid=id
    let active=true,inFlight=false,pending=false
    const ctl=new AbortController()
    let timer:number|undefined
    async function fetchDetail(){
      if (!active) return
      if(inFlight){pending=true;return}
      inFlight=true
      try{
        const data=await api.detail(wid,ctl.signal)
        if(active){
          setDetail(prev=>prev?.id===data.id&&prev.event_cursor>data.event_cursor?prev:data)
          setError('')
        }
      }catch(err){if(active)setError(errorMessage(err))}
      finally{
        if(active)setLoading(false)
        inFlight=false
        if(active&&pending){pending=false;void fetchDetail()}
      }
    }
    function schedule(){
      if(timer!==undefined)window.clearTimeout(timer)
      timer=window.setTimeout(()=>{timer=undefined;void fetchDetail();changeRef.current()},140)
    }
    refreshRef.current=()=>void fetchDetail()
    void fetchDetail()
    const poll=window.setInterval(()=>void fetchDetail(),4000)
    // Native EventSource retains Last-Event-ID. If a non-200 response closes it
    // permanently, explicitly reopen from the last received durable cursor.
    let source: EventSource | undefined
    let reopenTimer: number | undefined
    let lastSeq=0, reconnectDelay=1000
    function handle(event: MessageEvent){
      if(!active)return
      try{
        const value=JSON.parse(event.data) as WorkflowEvent
        if(value.workflow_id!==wid || !Number.isInteger(value.event_seq) || value.event_seq<1)return
        lastSeq=Math.max(lastSeq,value.event_seq)
        setEvents(prev=>mergeEvents(prev,value))
        schedule()
      }catch{/* Invalid event does not corrupt the durable detail snapshot. */}
    }
    function openStream(){
      if(!active)return
      source?.close()
      const current=new EventSource(api.events(wid,lastSeq))
      source=current
      current.onopen=()=>{if(active&&source===current){setStream('live');reconnectDelay=1000;schedule()}}
      current.onerror=()=>{
        if(!active||source!==current)return
        setStream('reconnecting');void fetchDetail()
        if(current.readyState===EventSource.CLOSED&&reopenTimer===undefined){
          reopenTimer=window.setTimeout(()=>{reopenTimer=undefined;openStream()},reconnectDelay)
          reconnectDelay=Math.min(reconnectDelay*2,8000)
        }
      }
      EVENT_TYPES.forEach(type=>current.addEventListener(type,handle as EventListener))
    }
    openStream()
    return()=>{
      active=false;source?.close();ctl.abort();window.clearInterval(poll)
      if(timer!==undefined)window.clearTimeout(timer)
      if(reopenTimer!==undefined)window.clearTimeout(reopenTimer)
      refreshRef.current=()=>{}
    }
  },[id])
  return {detail:detail?.id===id?detail:null,events:events.filter(e=>e.workflow_id===id),stream,error,loading,refresh:useCallback(()=>refreshRef.current(),[])}
}
