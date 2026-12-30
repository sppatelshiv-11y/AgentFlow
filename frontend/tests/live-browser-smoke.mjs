/* Use only against the isolated mock-provider stack; no real Gemini billing. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
if(process.env.AGENTFLOW_MOCK_TEST!=='1') throw Error('This test requires an isolated mock-provider stack')
const base=process.env.DASHBOARD_URL||'http://localhost:5173'
const browser=await chromium.launch({headless:true,executablePath:process.env.BROWSER_EXECUTABLE||undefined,args:['--no-sandbox','--disable-dev-shm-usage']})
const page=await browser.newPage({viewport:{width:1280,height:900},acceptDownloads:true})
const errors=[]
page.on('pageerror',e=>errors.push(e.message))
try{
  await page.goto(base)
  await page.getByText('API online',{exact:true}).waitFor({timeout:30000})
  await page.getByRole('button',{name:'New workflow',exact:true}).click()
  const dialog=page.getByRole('dialog',{name:'New workflow'})
  await dialog.getByLabel('Execution mode').selectOption('live')
  await dialog.getByLabel('Your name').fill('Integration Candidate')
  await dialog.getByLabel('Skills (comma-separated)').fill('Python, React')
  await dialog.getByLabel('Education, experience & projects (one confirmed fact per line)').fill('Built Python APIs')
  await dialog.getByLabel('Preferred locations').fill('India')
  await dialog.getByRole('checkbox').check()
  const submitted=page.waitForResponse(r=>r.url().endsWith('/api/v1/workflows')&&r.request().method()==='POST'&&r.status()===202)
  await dialog.getByRole('button',{name:'Start workflow'}).click()
  const {id}=await(await submitted).json()
  await page.locator('[data-stage="evaluation"][data-status="completed"]').waitFor({timeout:90000})
  const result=(await (await page.request.get(base+'/api/v1/workflows/'+id)).json()).result
  assert.equal(result.provider,'live_ats');assert.equal(result.unique_jobs,27);assert.equal(result.resumes.length,10)
  await page.getByText('Review shortlisted roles & resume drafts').click()
  await page.getByRole('link',{name:'Open official posting ↗'}).first().waitFor()
  const resume=page.locator('.output-resumes details').first()
  await resume.locator('summary').click()
  const dl=page.waitForEvent('download')
  await resume.getByRole('button',{name:'Download resume (.txt)'}).click()
  assert.match((await dl).suggestedFilename(),/^resume-.*\.txt$/)
  await page.getByText('All analyzed postings (27)').click()
  assert.equal(await page.locator('.live-list article').count(),27)
  await page.getByText('Source coverage',{exact:true}).click()
  assert.equal(await page.locator('.source-grid span').count(),3)
  await page.setViewportSize({width:390,height:844})
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'mobile overflow')
  assert.equal(errors.length,0,errors.join('; '))
  console.log(JSON.stringify({status:'passed',provider_transport:'mocked',jobs:27,resumes:10,source_count:3,download:true,mobile_no_overflow:true,console_errors:0}))
}finally{await browser.close()}
