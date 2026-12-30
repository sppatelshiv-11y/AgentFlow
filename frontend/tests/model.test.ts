import {describe,it,expect} from 'vitest'
import {canArmCrash,completedStages,describeEvent,displayStatus,duration,mergeEvents,num} from '../src/model'
import type {RunDetail,RunNode,Status,WorkflowEvent} from '../src/types'
function node(node_key:string,status:Status):RunNode{return {node_key,status,agent:node_key,attempt_count:1,max_attempts:4,next_retry_at:null,started_at:null,completed_at:null,updated_at:''}}
function event(seq:number):WorkflowEvent{return {workflow_id:'run',event_seq:seq,event_type:'node.completed',node_key:'search',payload:{checkpoint_id:3,latency_ms:150},created_at:''}}
describe('workflow display contract',()=>{
  it('does not claim completed until the search merge completes',()=>{
    expect(displayStatus('search',[node('search.a','completed'),node('search.b','completed'),node('search.c','completed'),node('search','queued')])).toBe('running')
    expect(displayStatus('search',[node('search','completed')])).toBe('completed')
  })
  it('shows missing nodes queued and preserves failed/recovering states',()=>{
    expect(displayStatus('analysis',[])).toBe('queued')
    expect(displayStatus('search',[node('search.b','recovering'),node('search.a','running')])).toBe('recovering')
    expect(displayStatus('search',[node('search.b','failed'),node('search.a','running')])).toBe('failed')
    expect(displayStatus('search',[node('search','cancelled'),node('search.a','completed')])).toBe('cancelled')
  })
  it('counts logical stages, not shards',()=>{
    expect(completedStages([node('planner','completed'),node('search.a','completed'),node('search.b','completed'),node('search','queued')])).toBe(1)
  })
  it('replays events without duplicates, in order and bounded',()=>{
    let events=mergeEvents([],event(3))
    events=mergeEvents(events,event(1));events=mergeEvents(events,event(2))
    expect(mergeEvents(events,event(2)).map(e=>e.event_seq)).toEqual([1,2,3])
    expect(mergeEvents(events,event(4),2).map(e=>e.event_seq)).toEqual([3,4])
    expect(describeEvent(event(1)).body).toContain('Checkpoint #3')
  })
  it('disables crash on terminal runs, begun resumes, or armed or consumed faults',()=>{
    const detail={status:'running',nodes:[],fault_injection:{enabled:true,crash_armed:false,crash_consumed:false}} as unknown as RunDetail
    expect(canArmCrash(detail,true)).toBe(true)
    expect(canArmCrash(detail,false)).toBe(false)
    expect(canArmCrash({...detail,status:'completed'},true)).toBe(false)
    expect(canArmCrash({...detail,nodes:[node('resume','running')]},true)).toBe(false)
    expect(canArmCrash({...detail,fault_injection:{enabled:true,crash_armed:true,crash_consumed:false}},true)).toBe(false)
  })
  it('keeps unknown metrics distinct from zero and formats duration deterministically',()=>{
    expect(num(null)).toBe('—');expect(num(0)).toBe('0')
    expect(duration('2026-01-01T00:00:00Z','2026-01-01T00:01:05Z')).toBe('1m 5s')
  })
})
