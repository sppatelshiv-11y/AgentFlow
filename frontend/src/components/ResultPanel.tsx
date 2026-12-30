import { CheckCircle2, Download, FileText, Target, ChevronDown } from 'lucide-react'
import { num, shortId } from '../model'
import type { RunDetail, Resume } from '../types'

function saveFile(text:string,type:string,name:string){
  const file=new Blob([text],{type})
  const url=URL.createObjectURL(file)
  const anchor=document.createElement('a')
  anchor.href=url;anchor.download=name;anchor.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
function safeJobLink(url?:string){
  if(!url)return undefined
  try{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password?u.href:undefined}catch{return undefined}
}
function downloadResume(res:Resume){
  const text=[res.name,'Target: '+res.target_title+' · '+res.company,'Graduation: '+res.graduation_year,'','SUMMARY',res.summary,'','SKILLS',res.skills.join(' · '),'','EXPERIENCE / PROJECTS',...res.projects.map(p=>'• '+p)].join('\n')
  saveFile(text,'text/plain;charset=utf-8',`resume-${res.company.replace(/[^a-zA-Z0-9_-]/g,'-')}-${res.job_id}.txt`)
}
export function ResultPanel({detail}:{detail:RunDetail}) {
  const r=detail.result
  if(!r)return null
  const live=r.provider==='live_ats'
  function download(){saveFile(JSON.stringify(r,null,2),'application/json',`agentflow-${shortId(detail.id)}-result.json`)}
  return <section className="panel result-panel">
    <div className="panel-header"><div><h2><CheckCircle2 size={19}/> Workflow output</h2><p>{live?'Live employer postings · Gemini analysis & factual resume drafts':'Synthetic fixture results · grounded resume drafts'}</p></div>
    <button className="btn secondary" onClick={download}><Download size={16}/> Export JSON</button></div>
    <div className="output-stats"><div><span>Internships</span><strong>{r.unique_jobs}</strong></div><div><span>Shortlisted</span><strong>{r.shortlist.length}</strong></div><div><span>Resumes</span><strong>{r.resumes.length}</strong></div><div><span>{live?'Grounded drafts':'Fixture accuracy'}</span><strong>{live?`${r.evaluation.grounded_resumes}/${r.evaluation.resume_count}`:r.evaluation.accuracy_score===null?'—':num(r.evaluation.accuracy_score*100,1)+'%'}</strong></div></div>
    {live&&<div className="live-coverage"><strong>{r.unique_jobs}/100 target postings analyzed</strong> · {r.evaluation.source_successes??0}/{r.evaluation.source_count??0} boards responded. {r.unique_jobs<100?'Fewer live opportunities were available within the configured boards. No synthetic jobs were added.':''}<p>Verify pay, eligibility and application status before applying. Unknown conditions are marked; scores are model estimates.</p><p>LLM tokens: {r.evaluation.prompt_tokens!=null&&r.evaluation.completion_tokens!=null?num(r.evaluation.prompt_tokens+r.evaluation.completion_tokens):'—'} · estimated charge: {r.evaluation.estimated_cost_usd!=null?'$'+num(r.evaluation.estimated_cost_usd,6):'Unknown (rates not configured)'}</p></div>}
    <details className="checkpoint-details output-details"><summary><span><FileText size={17}/> Review shortlisted roles & resume drafts</span><ChevronDown size={16}/></summary>
      <div className="output-jobs">{r.shortlist.map(j=><article key={j.id}><div><strong>{j.title}</strong><p>{j.company} · {j.location}</p><span className="matched-skills">{j.matched_skills.join(' · ')}</span>{live&&<><p className="output-job-reason">{j.reason}</p><p>Eligibility: {j.eligible} · Paid: {j.paid}</p>{safeJobLink(j.url)&&<a className="job-link" href={safeJobLink(j.url)} target="_blank" rel="noreferrer noopener">Open official posting ↗</a>}</>}</div><span className="score">{num(j.score*100,1)}% match</span></article>)}</div>
      <div className="output-resumes">{r.resumes.map(res=><details key={res.job_id}><summary>{res.target_title} · {res.company}<ChevronDown size={15}/></summary><p><strong>{res.name}</strong> · Class of {res.graduation_year}</p><p>{res.summary}</p><p>{res.skills.join(', ')}</p><ul>{res.projects.map((project,i)=><li key={i}>{project}</li>)}</ul>{live&&<button className="btn secondary resume-download" onClick={()=>downloadResume(res)}><Download size={14}/> Download resume (.txt)</button>}</details>)}</div>
    </details>
    {live&&<>
      <details className="checkpoint-details output-details"><summary><span>All analyzed postings ({r.jobs?.length??0})</span><ChevronDown size={16}/></summary><div className="output-jobs live-list">{r.jobs?.map(j=>{const a=r.judgments?.find(x=>x.id===j.id);return <article key={j.id}><div><strong>{j.title}</strong><p>{j.company} · {j.location}</p><p className="output-job-reason">{a?.reason??'Not evaluated'}</p>{a&&<p>Eligibility: {a.eligible} · Paid: {a.paid}</p>}{safeJobLink(j.url)&&<a className="job-link" href={safeJobLink(j.url)} target="_blank" rel="noreferrer noopener">Open official posting ↗</a>}</div><span className="score">{a?num(a.score*100,0)+'%':'—'}</span></article>})}</div></details>
      <details className="checkpoint-details output-details"><summary><span>Source coverage</span><ChevronDown size={16}/></summary><div className="source-grid">{r.sources?.map(s=><span key={s.board} data-state={s.status} title={s.error}>{s.board}: {s.status==='ok'?`${s.count} roles`:s.status.replaceAll('_',' ')}</span>)}</div></details>
    </>}
    <div className="accuracy-note"><Target size={16}/><span>{r.evaluation.accuracy_method} · {r.evaluation.sample_count??r.evaluation.analyzed_count??'—'} evaluated records · {r.evaluation.grounded_resumes}/{r.evaluation.resume_count} grounded drafts</span></div>
  </section>
}
