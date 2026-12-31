// Real meeting UI and asset allowlist. Requests, histories and turns are all fixtures.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

const peer = {key:'c',name:'Codex',harness:'codex',session:'c1',role:'负责代码评审'}
const agent = {key:'a',name:'Antigravity',harness:'agy',session:'a1',backend:'cli'}
const error = 'This feature is not available in your location.'
const answer = {...peer,text:'原轮的建议',status:'completed',turn:'ct'}
const question = {text:'请再检查一次。',quote:{index:1,from:peer.name,key:peer.key,text:'引用片段'}}
const failed = {...agent,turn:'t0',request:'r0',status:'failed',error}
const legacy = [{text:'上一个问题'},{...answer,text:'引用片段'},question,answer,failed]

async function fixture(t,messages=legacy,{failOnce=false}={}) {
  const home = await mkdtemp(join(tmpdir(),'cantori-retry-'))
  const server = spawn('cantori',['--home',home,'--state-dir',join(home,'state'),'web','--no-open'],{cwd:home})
  t.after(async()=>{
    if (server.exitCode===null) server.kill()
    await rm(home,{recursive:true,force:true})
  })
  const {value} = await createInterface({input:server.stdout})[Symbol.asyncIterator]().next()
  const url = new URL(value.match(/http:\/\/\S+/)[0])
  const browser = await chromium.launch({channel:'chrome'})
  t.after(()=>browser.close())
  const page = await browser.newPage({locale:'zh-CN'})
  page.setDefaultTimeout(6000)
  const record = {id:'r1',title:'重试',cwd:home,revision:1,agents:['codex','agy']}
  let room = {members:[peer,agent],messages,title:record.title,cwd:home,mode:'round'}
  const init = {welcomed:true,cwd:home,lastRoom:record.id,theme:'system',profiles:[],followed:[],
    drivers:{codex:{installed:true},agy:{installed:true}}}
  const sends = [], issues = []
  page.on('pageerror',e=>issues.push(e.message))
  await page.route('**/*',route=>{
    const req = route.request(), dest = new URL(req.url())
    if (dest.origin!==url.origin) {
      issues.push(dest.href)
      return route.abort()
    }
    if (dest.pathname!=='/api') return route.continue()
    const data = req.postDataJSON()
    const ok = json=>route.fulfill({json})
    switch (data.action) {
      case 'init': return ok(init)
      case 'history': return ok([record])
      case 'load': return ok({...record,room})
      case 'workspace.focus': return ok({})
      case 'session.check': return ok(failOnce && sends.length===1 ? {recovery:'fresh'} : {})
      case 'save':
        if (data.revision!==record.revision) issues.push('stale save')
        room = data.room
        record.revision++
        return ok(record)
      case 'send':
      case 'create':
        sends.push(data)
        return ok({sessionId:data.action==='create'?'a2':data.session,turnId:'t'+sends.length})
      case 'read': return ok(failOnce && sends.length===1 ? {status:'failed',error} : {status:'completed',text:'重试成功'})
      default:
        issues.push(data.action)
        return route.fulfill({status:400,json:{error:data.action}})
    }
  })
  const loc = s=>page.locator(s)
  await page.goto(url.href)
  await loc('.messages .answer').first().waitFor()
  const open = async()=>{
    const count = sends.length
    await loc('.messages .retry-turn').last().click()
    await loc('dialog[open] .primary').waitFor()
    assert.equal(sends.length,count)
    return loc('dialog[open]').textContent()
  }
  const confirm = async()=>{
    await loc('dialog[open] .primary').click()
    await loc('.send[aria-label="发送"]').waitFor()
    assert.deepEqual(issues,[])
  }
  return {page,loc,sends,open,confirm,saved:()=>room}
}

test('Legacy roundtable retry keeps the draft and quoted question, targets just the failed CLI',async t=>{
  const {page,loc,sends,open,confirm,saved} = await fixture(t)
  const draft = '下一轮的草稿'
  await loc('#prompt').fill(draft)
  const preview = await open()
  assert.match(preview,/地区|区域|位置/)
  assert.ok(preview.includes(answer.text))
  await page.keyboard.press('Escape')
  assert.equal(sends.length,0)
  await open()
  await confirm()
  assert.equal(sends.length,1)
  const [request] = sends
  assert.deepEqual([request.action,request.harness,request.session],['send','agy','a1'])
  assert.ok(request.request && request.request!==failed.request)
  for (const fragment of [answer.text,question.quote.text,question.text]) assert.ok(request.message.includes(fragment))
  assert.ok(!request.message.includes(draft) && !request.message.includes(error))
  assert.equal(await loc('#prompt').inputValue(),draft)
  const rows = saved().messages
  assert.equal(rows[legacy.length-1].error,error)
  assert.equal(rows.at(-2).to,agent.name)
  assert.deepEqual(rows.at(-2).quote,question.quote)
  assert.equal(rows.at(-1).status,'completed')
  await page.reload()
  await loc('.messages .answer').filter({hasText:'重试成功'}).waitFor()
  assert.equal(sends.length,1)
  assert.equal(await loc('.messages .retry-turn').count(),0)
})

test('A failed Codex turn retains its partial reply and retries with the visible role',async t=>{
  const partial = {...answer,status:'failed',error:'Runner stopped',request:'prev'}
  const {page,loc,sends,open,confirm,saved} = await fixture(t,[{text:'检查代码'},partial])
  await page.reload()
  await loc('.messages .failure summary').click()
  assert.match(await loc('.messages .failure').innerText(),/Runner stopped[\s\S]*prev/)
  assert.ok((await open()).includes(peer.role))
  await confirm()
  assert.equal(sends.length,1)
  assert.deepEqual([sends[0].harness,sends[0].session,sends[0].message],['codex','c1',peer.role+'\n\n检查代码'])
  assert.equal(saved().messages[1].text,answer.text)
})

test('Another failure can be retried with a confirmed fresh CLI session, without parallel peers',async t=>{
  const {sends,open,confirm,saved} = await fixture(t,[{text:'独立回答',mode:'parallel'},answer,failed],{failOnce:true})
  await open()
  await confirm()
  assert.equal(saved().messages.at(-1).status,'failed')
  assert.match(await open(),/新.*会话/)
  await confirm()
  assert.deepEqual(sends.map(r=>[r.action,r.harness,r.session]),[['send','agy','a1'],['create','agy',undefined]])
  assert.equal(sends[1].backend,'cli')
  assert.notEqual(sends[1].request,sends[0].request)
  assert.equal(saved().members[1].session,'a2')
  for (const r of sends) assert.ok(r.message.includes('独立回答') && !r.message.includes(answer.text))
})

test('A summary retry excludes material from later turns',async t=>{
  const {sends,open,confirm} = await fixture(t,[{text:'开始'},answer,{text:'总结',summary:true},failed,
    {text:'后续保密问题'},{...answer,text:'后续保密回答'}])
  await open()
  await confirm()
  assert.equal(sends.length,1)
  assert.ok(sends[0].message.includes(answer.text))
  assert.doesNotMatch(sends[0].message,/后续保密/)
})

test('No retry for ambiguous delivery, paused reads, removed participants or changed sessions',async t=>{
  const {loc,sends} = await fixture(t,[question,
    {...failed,status:'unconfirmed',turn:null,error:'CLI timeout'},{...failed,status:'paused'},
    {...failed,key:'removed'},{...failed,session:'old'}])
  assert.equal(await loc('.messages .answer').count(),4)
  assert.equal(await loc('.messages .retry-turn:enabled').count(),0)
  assert.deepEqual(sends,[])
})
