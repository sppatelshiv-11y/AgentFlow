/* Run against an existing, complete backend + frontend. Uses development fault injection.
   BROWSER_EXECUTABLE is optional; otherwise Playwright's installed Chromium is used. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
const base=process.env.DASHBOARD_URL || 'http://localhost:5173'
const screenshotDir=process.env.SCREENSHOT_DIR || 'test-results'
await mkdir(screenshotDir,{recursive:true})
const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXECUTABLE||undefined,args:['--no-sandbox','--disable-dev-shm-usage']})
const page=await browser.newPage({viewport:{width:1440,height:1000},acceptDownloads:true})
const errors=[]
page.on('pageerror',e=>errors.push(e.message))
const timeout=60000
async function create(crash){
  await page.getByRole('button',{name:'New workflow',exact:true}).click()
  const dialog=page.getByRole('dialog',{name:'New workflow'})
  await dialog.waitFor()
  if(crash)await dialog.getByRole('checkbox').check()
  const response=page.waitForResponse(r=>r.url().includes('/api/v1/workflows')&&r.request().method()==='POST'&&r.status()===202)
  await dialog.getByRole('button',{name:'Start workflow',exact:true}).click()
  const data=await(await response).json()
  await page.waitForFunction(id=>new URL(location.href).searchParams.get('run')===id,data.id)
  return data.id
}
async function getDetail(id){
  return await (await page.request.get(base+'/api/v1/workflows/'+id)).json()
}
async function waitStage(stage,status){
  await page.locator(`[data-stage="${stage}"][data-status="${status}"]`).waitFor({timeout})
}
try{
  await page.goto(base,{waitUntil:'domcontentloaded'})
  await page.getByText('API online',{exact:true}).waitFor({timeout})
  await page.screenshot({path:screenshotDir+'/initial.png',fullPage:true})
  const normal=await create(false)
  await waitStage('evaluation','completed')
  let detail=await getDetail(normal)
  assert.equal(detail.status,'completed')
  assert.equal(detail.result.unique_jobs,100)
  assert.equal(detail.result.resumes.length,10)
  await page.getByRole('heading',{name:'Workflow output'}).waitFor()
  const downloadPromise=page.waitForEvent('download')
  await page.getByRole('button',{name:'Export JSON'}).click()
  const download=await downloadPromise
  assert.match(download.suggestedFilename(),/^agentflow-.*-result\.json$/)
  const crash=await create(false)
  // Arm existing run via dashboard control before Resume starts.
  const crashBtn=page.getByRole('button',{name:'Simulate crash',exact:true})
  await crashBtn.click({timeout:10000})
  await page.getByText(/Crash armed for #/).waitFor({timeout:10000})
  await page.locator('[data-event="node.fault_injected"]').waitFor({timeout})
  await page.screenshot({path:screenshotDir+'/crash.png',fullPage:true})
  await page.getByRole('button',{name:'Resume',exact:true}).click()
  await page.getByText(/Resume requested for #/).waitFor({timeout:10000})
  await waitStage('evaluation','completed')
  detail=await getDetail(crash)
  assert.equal(detail.status,'completed')
  assert.equal(detail.recovery_count,1)
  const nodes=Object.fromEntries(detail.nodes.map(n=>[n.node_key,n.attempt_count]))
  assert.equal(nodes.resume,2);assert.equal(nodes.search,1);assert.equal(nodes.analysis,1)
  await page.waitForFunction(()=>Number(document.querySelector('[data-testid="recovered-tasks"]').textContent)>=1,null,{timeout})
  await page.locator('[data-stage="resume"] .stage-attempt strong').waitFor()
  assert.equal(await page.locator('[data-stage="resume"] .stage-attempt strong').innerText(),'2')
  await page.locator('[data-event="workflow.completed"]').waitFor({timeout})
  await page.getByRole('button',{name:'View all events'}).click()
  await page.waitForFunction(count=>document.querySelectorAll('[data-testid="event-list"] [data-event]').length===count,detail.event_cursor,{timeout})
  const shown=await page.locator('[data-testid="event-list"] [data-event]').count()
  assert.equal(shown,detail.event_cursor)
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:'instant'}))
  await page.screenshot({path:screenshotDir+'/completed.png',fullPage:true})
  await page.getByRole('button',{name:'Show less'}).click()
  // Navigation to an earlier run switches the EventSource and detail snapshot.
  await page.getByRole('button',{name:new RegExp('Select workflow '+normal.slice(0,8))}).click()
  await page.waitForFunction(id=>new URL(location.href).searchParams.get('run')===id,normal)
  await waitStage('evaluation','completed')
  assert.equal(await page.locator('[data-stage="resume"] .stage-attempt strong').innerText(),'1')
  // Simulate an SSE proxy outage: REST detail stays available, stream must reconnect.
  let blockEvents=true
  const sseRoute=/\/api\/v1\/workflows\/[^/]+\/events\?after=/
  await page.route(sseRoute,route=>blockEvents?route.fulfill({status:503,body:'temporary SSE outage'}):route.continue())
  await page.reload()
  await waitStage('evaluation','completed')
  await page.locator('.stream-label.reconnecting').waitFor({timeout:15000})
  blockEvents=false
  await page.locator('.stream-label.live').waitFor({timeout:20000})
  await page.locator('[data-event="workflow.completed"]').waitFor({timeout:20000})
  await page.unroute(sseRoute)
  assert.equal(await page.locator('[data-stage="resume"] .stage-attempt strong').innerText(),'1')
  // Filter works and responsive layout does not horizontally overflow the page.
  await page.getByRole('combobox',{name:'Filter workflow status'}).selectOption('failed')
  await page.getByText('No matching runs').waitFor()
  await page.getByRole('combobox',{name:'Filter workflow status'}).selectOption('all')
  await page.setViewportSize({width:390,height:844})
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:'instant'}))
  await page.screenshot({path:screenshotDir+'/mobile.png',fullPage:true})
  const layout=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,overflow:[...document.querySelectorAll('*')].filter(e=>e.getBoundingClientRect().right>innerWidth+1 && getComputedStyle(e).position==='absolute').map(e=>e.className)}))
  assert(layout.scrollWidth<=layout.width+1,'Mobile document overflows horizontally: '+JSON.stringify(layout))
  assert.equal(errors.length,0,errors.join('; '))
  console.log(JSON.stringify({normal,crash,checkpoints:detail.checkpoints.length,resume_attempts:nodes.resume,search_attempts:nodes.search,analysis_attempts:nodes.analysis,sse_events_replayed:shown,recoveries:detail.recovery_count,console_errors:errors.length,sse_reconnected:true,mobile_no_overflow:true},null,2))
}finally{await browser.close()}
