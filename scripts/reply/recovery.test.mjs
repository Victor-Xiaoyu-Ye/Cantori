// Run with an editable Cantori installation and Chrome. Only static assets use
// the real local server. All histories, CLI receipts and turns are fixtures.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { test } from 'node:test'
import { chromium } from 'playwright-core'

const source = '11111111-1111-4111-8111-111111111111'
const child = '22222222-2222-4222-8222-222222222222'
const fresh = '33333333333343338333333333333333'
const writer = 'thread/resume: thread '+source+' already has an active writer'
const missing = 'Missing native agy CLI ID. Check the previous turn before creating a new session'
const prompt = '继续核实最新的一轮，请不要修改文件。'

async function reopen(t,partial=false,cachedBusy=false) {
  let previews = 0
  const home = await mkdtemp(join(tmpdir(),'cantori-recovery-'))
  const project = join(home,'second-project')
  await mkdir(project)
  const server = spawn('cantori',['--home',home,'--state-dir',join(home,'state'),'web','--no-open'],{cwd:home})
  t.after(async()=>{
    if (server.exitCode===null) server.kill()
    await rm(home,{recursive:true,force:true})
  })
  const lines = createInterface({input:server.stdout})
  const {value} = await lines[Symbol.asyncIterator]().next()
  const url = new URL(value.match(/http:\/\/\S+/)[0])
  const browser = await chromium.launch({channel:'chrome'})
  t.after(()=>browser.close())
  const page = await browser.newPage({locale:'zh-CN'})
  page.setDefaultTimeout(6000)
  const origin = {source:'codex',nativeId:source}
  const members = [
    {key:'c',name:'Codex',harness:'codex',session:origin.nativeId,provider:'openai',cwd:home,origin,originTitle:'原来的项目'},
    {key:'a',name:'Antigravity',harness:'agy',session:'44444444444444448444444444444444',backend:'cli',cwd:project}
  ]
  const yesterday = Date.now()-86400_000
  function round(text,offset,succeeded=false) {
    const time = yesterday+offset
    return [{text,time}, ...members.map(({name,key,harness},i)=>({
      name,key,harness,time:time+i+1,request:'old-'+offset+'-'+key,
      ...(succeeded && key==='c' ?
        {status:'completed',text:'这一条已经收到',session:origin.nativeId,turn:'old-turn'} :
        {status:'unconfirmed',error:key==='c'?writer:missing})
    }))]
  }
  const messages = [...round('昨天最早的提问',0),...round(prompt,1000,partial)]
  const record = {id:'55555555555545558555555555555555',title:'昨日会议',cwd:home,revision:9,updated:yesterday,agents:['codex','agy']}
  let room = {members,messages,title:record.title,cwd:home,mode:'parallel'}
  const init = {welcomed:true,cwd:home,lastRoom:record.id,theme:'system',profiles:[],followed:[],
    drivers:{codex:{installed:true,capabilities:{supportsFork:true}},agy:{installed:true}}}
  const actions = [], issues = []
  page.on('pageerror',e=>issues.push(e.message))
  await page.route('**/*',route=>{
    const req = route.request()
    const dest = new URL(req.url())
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
      case 'session.check': return ok({recovery:'fresh'})
      case 'native.preview':
        if (cachedBusy && ++previews===1) return ok({...origin,reason:'busy',resumeAvailable:false,messages:[]})
        return ok({...origin,cwd:home,provider:'openai',resumeAvailable:true,messages:[]})
      case 'save':
        if (data.revision!==record.revision) issues.push('stale revision')
        room = data.room
        record.revision++
        return ok(record)
      case 'branch':
        actions.push(data)
        return ok({sessionId:child,provider:'openai'})
      case 'send':
      case 'create': {
        const saved = room.members.find(m=>m.harness===data.harness)
        if (data.action==='send' && saved?.session!==data.session) issues.push('send preceded session save')
        actions.push(data)
        return ok({sessionId:data.action==='create'?fresh:data.session,turnId:'turn-'+actions.length})
      }
      case 'read': return ok({status:'completed',text:'完成 '+data.session})
      default:
        issues.push(data.action)
        return route.fulfill({status:400,json:{error:'unexpected '+data.action}})
    }
  })
  await page.goto(url.href)
  const loc = selector=>page.locator(selector)
  if (cachedBusy) {
    await loc('.context-tools').getByText('原会话正在运行').waitFor()
    await loc('#prompt').fill('尚未发送的草稿')
    await loc('.messages .recover-turn').last().click()
    assert.equal(await loc('#prompt').inputValue(),'尚未发送的草稿')
    await loc('#prompt').fill('')
  }
  await loc('.messages .recover-turn').last().click()
  assert.equal(await loc('#prompt').inputValue(),prompt)
  assert.deepEqual(actions,[])
  await loc('.send').click()
  await loc('dialog[open] .primary').waitFor()
  assert.deepEqual(actions,[])
  const preview = await loc('dialog[open] .recovery-note').innerText()
  assert.match(preview,/新建 Antigravity CLI 会话/)
  assert.match(preview,/不自动传入旧对话/)
  async function confirm() {
    await loc('dialog[open] .primary').click()
    // The composer returns to Send only after the final saves have resolved.
    await loc('.send[aria-label="发送"]').waitFor()
    assert.deepEqual(issues,[])
  }
  return {page,loc,actions,project,confirm,saved:()=>room}
}

test('Reopen both failed agents, confirm recovery, then continue on the saved sessions', {timeout:45000}, async t=>{
  const {page,loc,actions,project,confirm,saved} = await reopen(t)
  const choice = loc('dialog .recovery-choice')
  assert.equal(await choice.inputValue(),'fork')
  assert.equal(await choice.locator('option[value=send]').count(),1)
  assert.deepEqual(actions,[])
  await confirm()
  assert.equal(actions.length,3)
  assert.equal(await loc('.recover-turn').count(),0)
  const codex = actions.filter(a=>a.harness==='codex')
  assert.deepEqual(codex.map(a=>[a.action,a.session]),[['branch',source],['send',child]])
  assert.equal(codex[0].message,undefined)
  assert.ok(codex[0].request && codex[0].request!==codex[1].request)
  assert.ok(codex[1].message.includes(prompt))
  const agy = actions.find(a=>a.harness==='agy')
  assert.equal(agy.action,'create')
  assert.equal(agy.backend,'cli')
  assert.equal(agy.session,undefined)
  assert.equal(agy.cwd,project)
  assert.ok(agy.message.includes(prompt))
  assert.deepEqual(saved().members.map(m=>m.session),[child,fresh])
  assert.equal(saved().messages.filter(m=>m.status==='unconfirmed').length,4)
  await page.reload()
  await loc('.messages .answer').filter({hasText:'完成 '+fresh}).waitFor()
  const next = '下一个问题'
  await loc('#prompt').fill(next)
  await loc('.send').click()
  await loc('dialog[open] .primary').waitFor()
  assert.equal(await loc('.recovery-choice').count(),0)
  assert.equal(actions.length,3)
  await confirm()
  const later = actions.slice(3).sort((a,b)=>a.harness.localeCompare(b.harness))
  assert.deepEqual(later.map(a=>[a.action,a.harness,a.session,a.message]),
    [['send','agy',fresh,next],['send','codex',child,next]])
})

test('Only the failed agent receives a confirmed retry when its peer already answered', {timeout:45000}, async t=>{
  const {loc,actions,confirm} = await reopen(t,true)
  assert.match(await loc('.composer fieldset').innerText(),/Antigravity/)
  assert.equal(await loc('.recovery-choice').count(),0)
  assert.deepEqual(actions,[])
  await confirm()
  assert.deepEqual(actions.map(a=>[a.action,a.harness]),[['create','agy']])
  assert.ok(actions[0].message.includes(prompt))
})

test('Explicitly retrying the original Codex session never creates a branch', {timeout:45000}, async t=>{
  const {loc,actions,confirm} = await reopen(t)
  await loc('dialog .recovery-choice').selectOption('send')
  assert.deepEqual(actions,[])
  await confirm()
  assert.deepEqual(actions.filter(a=>a.harness==='codex').map(a=>[a.action,a.session]),
    [['send',source]])
})

test('Recheck a cached busy session without discarding a new draft or retrying uncertain delivery', {timeout:45000}, async t=>{
  const {page,loc,actions} = await reopen(t,false,true)
  await loc('dialog .recovery-choice').waitFor()
  await page.keyboard.press('Escape')
  const unsafe = await page.evaluate(async writer=>{
    const {refusal} = await import('/recovery.js')
    const msg = {status:'unconfirmed',harness:'codex',error:writer}
    return [{...msg,turn:'already-started'},{...msg,error:'CLI timeout'},{...msg,operation:'create'}]
      .some(record=>refusal(record))
  },writer)
  assert.equal(unsafe,false)
  assert.deepEqual(actions,[])
})
