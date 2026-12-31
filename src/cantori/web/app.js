import { $, api, avatar, brand, btn, close, messageTools, el, icon, id, input, label, modal,
  names, primary, product, agentName, shortPath, t, toast, tool, select } from './ui.js'
import { bus, commands, editMember, guide, invite, meetingSearch, member, sessions } from './views.js'

import {welcome, inProject} from './welcome.js'
import {field} from './flow.js'
import { reply, sourceButton, updateReply } from './reply.js'
import { selectionTools, quoteChip, quotePreview, quotedText, locate } from './citations.js'
import { reading, findLabel } from './reading.js'
import { recoveryNotice, recoveryPlans, branch, refusal, failedNotice, retrySource, retryWarning } from './recovery.js'
import { followTurn, visibleText } from './live.js'
import {blocked, contextPanel, excerptDialog} from './context.js'
import {checkUpdates, updateButton} from './updates.js'
import {applyTheme, themePicker} from './theme.js'

const newTitle = t('新会议','New meeting')
const addTitle = t('邀请 Agent','Invite agent')
const settingsTitle = t('本机环境','Local environment')
const toolsTitle = t('更多工具','More tools')
const importTitle = t('接入历史','Import history')
const everyone = t('所有成员','Everyone')
const modeLabel = {parallel:t('并行讨论','Parallel'), round:t('圆桌讨论','Roundtable')}
const summarize = t('总结会议','Summarize')
const demoTitle = t('如何缩短首屏加载时间？','How can we speed up first paint?')
const records = () => [...historyRows, {id:'example', title:demoTitle}]
const narrow = () => matchMedia('(max-width: 760px)').matches
let opening = 0, discoveries = [], scanId = 0, scannedAt = 0
let env, room, historyRows = [], draft = '', target = '', busy = false, stopping = false, confirmed = false
let reader, quote = null
let saves = Promise.resolve()
const live = new Set()

function fresh() {
  // Discovering an ACP profile does not opt the user into sending it prompts.
  const native = Object.keys(names).filter(key => key !== 'acp' && env.drivers[key]?.installed)
  return {id:id(), title:'', members:native.slice(0, 3).map(member),
    messages:[], cwd:env.cwd, mode:'parallel', revision:0}
}

function example() {
  const members = ['codex','claude','agy'].map(member)
  const answers = [
    t('**先测量，再决定改什么。** 我会录一次慢速网络下的加载过程，找到最大的可见元素，检查它是否在等待脚本执行。',
      '**Start with a trace on a slow network.** Identify the largest visible element and check whether it waits for JavaScript.'),
    t('如果首屏大图是瓶颈，直接在 `HTML` 中声明它并提供响应式尺寸。首屏以外的图片可以延迟加载。',
      'If the hero image is the bottleneck, put it in the `HTML` and provide responsive sizes. Lazy-load images below the fold.'),
    t('用同一台设备和网络各测五次，比较修改前后的中位数。\n\n| 指标 | 检查重点 |\n| --- | --- |\n| LCP | 首屏主图是否更早出现 |\n| CLS | 图片加载时布局是否稳定 |',
      'Run five tests on the same device and connection. Compare medians before and after the change.\n\n| Metric | What to check |\n| --- | --- |\n| LCP | Does the hero image appear sooner? |\n| CLS | Does the layout stay stable as images load? |'),
  ]
  return {...fresh(), id:'example', title:demoTitle, members, mode:'round',
    messages:[{text:demoTitle}, ...members.map((m,i) => ({name:m.name, harness:m.harness, key:m.key,
      text:answers[i], status:'completed'}))]}
}

async function refreshHistory() {
  historyRows = await api('history')
  sidebar()
}

// Only an explicit click turns a discovered title into a persisted link.
async function discover() {
  const ticket = ++scanId
  scannedAt = Date.now()
  if (!env.followed.length) { discoveries = []; sidebar(); return }
  const scans = await Promise.allSettled(env.followed.map(source=>api('native.list',{source})))
  if (ticket!==scanId) return
  discoveries=scans.flatMap(r=>r.status==='fulfilled'?r.value:[]).filter(r=>inProject(env,r))
    .sort((a,b)=>b.updated-a.updated)
  sidebar()
  if (scans.some(r=>r.status==='rejected'))
    toast(t('部分历史来源读取失败，可在「接入历史」中检查。','Some sources could not be read. Check Import history.'))
}

function discoveredRows() {
  const linked = historyRows.filter(r=>r.origin)
  const rows = discoveries.filter(d=>!linked.some(r=>sameOrigin(r.origin,d)))
  const open = async item=>{
    if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
    const [id] = await api('native.link',{selections:[{source:item.source,nativeId:item.nativeId}]})
    await refreshHistory()
    await openRoom(id)
  }
  if (!env.followed.length) return null
  const refresh=t('刷新当前项目','Refresh current project')
  return el('.discovered',el('.caption.bar',el('span.cut',{title:env.cwd},
    t('项目动态 · ','Discovered · ')+shortPath(env.cwd)),tool('round',refresh,discover)),
    rows.length ? rows.slice(0,6).map(d=>btn('nav.recent',d.title,()=>open(d),avatar(d.source,d.agent),
      el('span.cut',d.title))) : el('small',t('没有待接入的对话','No new chats')),
    rows.length>6 ? btn('soft',importTitle,()=>browse(),t('查看全部','View all')+' ('+rows.length+')') : null)
}

let focusing=Promise.resolve()
function remember(key) {
  focusing=focusing.then(()=>api('workspace.focus',{id:key})).catch(e=>toast(e.message))
  return focusing
}

// Serialize optimistic revisions even when several agents finish together.
function persist() {
  const r = room
  if (!r.title || r.id === 'example') return Promise.resolve()
  const job = saves.then(async () => {
    const firstSave = r.revision===0
    const saved = await api('save', {id:r.id, revision:r.revision, room:r})
    r.revision = saved.revision
    if (r === room) {
      sessionStorage.current = r.id
      if (firstSave) await remember(r.id)
    }
    const previous = historyRows[0]
    const next = {...saved, id:r.id, title:r.title}
    if (previous?.id===r.id) {
      historyRows[0] = next
      // Receipts and partial replies change the revision, not the sidebar.
      if (previous.title===next.title && previous.cwd===next.cwd &&
          previous.unassigned===next.unassigned && previous.projectName===next.projectName &&
          previous.agents?.length===next.agents?.length) return
    } else historyRows = [next, ...historyRows.filter(row => row.id !== r.id)]
    sidebar()
  })
  saves = job.catch(error => toast(error.message))
  return job
}

async function openRoom(key, track=true) {
  if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
  const ticket = ++opening
  await saves
  if (busy || ticket !== opening) return
  if (key === 'example') room = example()
  else if (!key) room = fresh()
  else {
    const record = await api('load', {id:key})
    if (busy || ticket !== opening) return
    room = {...record.room, id:record.id, origin:record.origin, revision:record.revision}
    // Never resume dispatching messages on page load.
    for (const msg of room.messages) {
      if (msg.status === 'pending') msg.status = msg.turn ? 'paused' : 'unconfirmed'
    }
  }
  sessionStorage.current = key || ''
  draft = target = ''
  quote = null
  confirmed = false
  document.body.classList.remove('show')
  render()
  if (track && key!=='example') await remember(key || '')
}

function sameOrigin(a,b) {
  return a && b && a.source === b.source && a.nativeId === b.nativeId
}

async function linkedMember(id) {
  const entry = await api('load',{id})
  const m = entry.room.members.find(item=>sameOrigin(item.origin,entry.origin))
  if (!m) throw new Error(t('未找到原会话成员','Original participant missing'))
  // Resolve native session and provider afresh when this team sends its first prompt.
  return {...member(m.harness),agent:m.agent,name:m.agent ? agentName(m.agent) : names[m.harness],origin:m.origin,originTitle:entry.title,cwd:m.cwd,role:m.role}
}

function addLinked(team,m) {
  const base = m.name
  let n = 1
  while (team.some(other=>other.name===m.name)) m.name = base + ' ' + (++n)
  team.push(m)
}

function browse(first=false) {
  if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
  document.body.classList.remove('show')
  welcome(env,historyRows,async (keys,together)=>{
    discover()
    if (!keys.length) { render(); return }
    await refreshHistory()
    if (!together) return openRoom(keys[0])
    const team = []
    for (const m of await Promise.all(keys.map(linkedMember))) addLinked(team,m)
    await openRoom('',false)
    room.members = team
    room.cwd = team.map(m=>historyRows.find(r=>sameOrigin(r.origin,m.origin))).find(r=>r?.cwd && !r.unassigned)?.cwd || env.cwd
    room.title = (t('团队 · ','Team · ') + team[0].originTitle).slice(0,120)
    render()
    await persist()
  },first)
}

function inviteHistory() {
  const rows = historyRows.filter(r=>r.origin && !room.members.some(m=>sameOrigin(m.origin,r.origin)))
  const question = t('添加历史会话','Add from history')
  const add = async row=>{
    const active = room
    const m = await linkedMember(row.id)
    if (busy || room!==active || room.members.length>=8 || room.members.some(p=>sameOrigin(p.origin,m.origin))) return
    addLinked(room.members,m)
    if (!room.title) {
      room.title=(t('团队 · ','Team · ')+m.originTitle).slice(0,120)
      if (!row.unassigned && row.cwd) room.cwd=row.cwd
    }
    close()
    confirmed = false
    render()
    await persist()
  }
  modal(question,el('p.muted',t('选择已接入的会话，成员将沿用自己的上下文。','Select a linked thread to keep its original context.')),
    el('.list',rows.map(r=>btn('row',r.title,()=>add(r),avatar(r.origin.source,r.origin.agent),
      el('span.grow.cut',r.title),icon('plus')))),
    btn('soft',importTitle,()=>{close(); browse()},icon('import',16),importTitle))
}

function transfer(m, rows) {
  if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
  const cwd = room.cwd
  excerptDialog(env,m,rows,async (key,text)=>{
    if (key) {
      await openRoom('',false)
      room.cwd=cwd
      room.members=[member(key)]
      draft=text
      remember('')
    } else {
      draft=text+draft
      confirmed=false
    }
    render()
    const field = $('#prompt')
    field.focus()
    field.setSelectionRange(draft.length,draft.length)
    field.scrollTop = field.scrollHeight
  },room.members.length>1)
}

function nav(key, title, action, extra) {
  return btn('nav', title, action, icon(key), title, extra)
}

function sidebar() {
  const aside = $('aside')
  const title = t('搜索会议','Search meetings')
  const scroll = aside.querySelector('.recents')?.scrollTop || 0
  const row = r=>btn('nav.recent' + (r.id === room.id ? '.selected' : ''),r.title,
    () => openRoom(r.id),r.origin ? avatar(r.origin.source,r.origin.agent) : icon(r.agents?.length>1?'layers':'chat',16),
    el('span.cut',r.title),r.id==='example' ? el('span.tag',t('示例','Demo')) : null)
  const groups = new Map()
  for (const r of historyRows.filter(r=>r.origin)) {
    const key = r.unassigned ? r.projectName || (r.origin.nativeId.startsWith('app:') ?
      'Antigravity App' : t('未关联项目','No project')) : r.cwd
    if (!groups.has(key)) groups.set(key,[])
    groups.get(key).push(row(r))
  }
  aside.replaceChildren(
    el('.bar.brand',brand(),tool('menu',t('收起侧栏','Hide sidebar'),toggle)),
    btn('new', newTitle, () => openRoom(), icon('plus'), newTitle, el('kbd','⌥ N')),
    nav('search', title, () => meetingSearch(records(), openRoom), el('kbd', '⌘ K')),
    nav('import',importTitle,()=>browse()),
    el('.recents',discoveredRows(),el('.caption',t('最近会议','Recent meetings')),records().filter(r=>!r.origin).map(row),
      ...Array.from(groups,([path,items])=>el('.group',
        el('.caption.line',{title:path},icon('folder',14),el('span.cut',shortPath(path)),el('span',String(items.length))),items))),
    nav('tools', toolsTitle, () => modal(toolsTitle,
      nav('book', t('快速上手','Quick start'), guide),
      nav('history', t('本机会话','Sessions'), () => modify(sessions)),
      nav('inbox', t('协作消息','Messages'), bus),
      nav('terminal', t('命令参考','CLI reference'), commands))),
    el('.foot', updateButton(env), btn('nav', settingsTitle, settings, icon('monitor'), el('.grow', settingsTitle,
      el('small', (Object.entries(env.drivers).filter(([key,d])=>key!=='acp' && d.installed).length +
        env.profiles.filter(p=>p.installed && !env.drivers[p.name]?.installed).length) + t(' 个可用 Agent',' agents detected'))),
    icon('sliders', 16))))
  aside.querySelector('.recents').scrollTop = scroll
}

function toggle() {
  document.body.classList.toggle(narrow() ? 'show' : 'hide')
}

function settings() {
  const check = t('重新检测','Check again')
  const reports = select({snapshot:t('会话快照','Session snapshot'), harnesses:t('环境诊断','Harness diagnostics'),
    nodes:t('节点列表','Nodes'), tunnels:t('隧道列表','Tunnels'), models:t('Codex 模型','Codex models')})
  const output = el('pre',{hidden:true})
  const inspect = t('查看','View')
  const show = async () => {
    const report = reports.value
    const result = await api('report', {report})
    if (reports.value !== report) return
    output.hidden = false
    output.textContent = result
  }
  reports.onchange = () => output.hidden = true
  modal(settingsTitle, el('small', product + ' ' + env.version + ' · ' + env.cwd), updateButton(env,'soft'),
    ...Object.entries(names).filter(([key])=>key!=='acp').map(([key, name]) => el('.line', avatar(key), el('.grow',name),
      env.drivers[key].installed ? el('span.ok', t('已检测','Detected')) : el('small', t('未检测到','Missing')))),
    env.profiles.length ? el('details.more-agents',el('summary',t('可选 ACP 工具','Optional ACP tools')),
      ...env.profiles.map(p=>el('.line',avatar('acp',p.name),el('span.grow',agentName(p.name)),
        p.installed ? el('span.ok', t('已检测','Detected')) : el('small', t('未检测到','Missing'))))) : null,
    el('small', t('检测结果仅代表找到可执行文件，不代表已登录。','Detection checks for executables, not sign-in status.')),
    el('.line',reports,btn('soft',inspect,show,inspect)), output,
    el('.bar', btn('soft', check, async () => { env = await api('init'); settings(); sidebar() },
      icon('round', 16), check), primary(t('快速上手','Quick start'), guide)))
}

function header() {
  const demo = room.id === 'example'
  const lang = t('EN','中文')
  const switchLanguage = async () => {
    if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
    sessionStorage.languageDraft = JSON.stringify({draft, target, quote, setup:room.title ? null : room})
    sessionStorage.language = t('en','zh')
    sessionStorage.current = room.title ? room.id : ''
    await saves
    location.reload()
  }
  const rename = t('重命名','Rename')
  const remove = t('删除会议','Delete meeting')
  const more = t('会议选项','Meeting options')
  const settings = ()=>modal(more,
    btn('row', rename, () => {
      const title = input(rename, room.title)
      modal(rename, title, primary(t('保存','Save'), async () => {
        if (!title.value.trim()) return
        room.title = title.value.trim()
        close()
        header()
        await persist()
      }))
    },icon('edit'),rename),
    btn('row',room.cwd,workdir,icon('folder'),el('span.cut',room.cwd)),
    btn('row.danger',remove,async()=>{
      if (!confirm(t('删除本地会议记录？CLI 会话将保留。','Delete this meeting? Keeps all CLI sessions.'))) return
      await saves
      await api('delete', {id:room.id, revision:room.revision})
      close()
      await openRoom()
      await refreshHistory()
    },icon('trash'),remove))
  $('header').replaceChildren(
    el('.line.grow', tool('menu', t('展开侧栏','Show sidebar'), toggle),
      el('strong.cut', room.title || newTitle),
      room.title && !demo && !busy ? tool('tools',more,settings) : null),
    room.title ? tool('search',findLabel,()=>reader?.find()) : null,
    room.title ? tool('download', t('导出 Markdown','Export Markdown'), exportNotes) : null,
    el('.line.utilities', btn('lang', lang, switchLanguage, lang),
      themePicker(), tool('panel',t('团队面板','Team panel'),()=>document.body.classList.toggle(
        matchMedia('(max-width:1050px)').matches?'team-open':'team-closed'))))
}

function exportNotes() {
  const lines = ['# ' + room.title, ...room.messages.flatMap(m => [
    '## ' + (m.name || t('你','You')) + (m.to ? ' → ' + m.to : ''),
    quotedText(m.text || '',m.quote), m.status && m.status !== 'completed' ? '[' + m.status + '] ' + (m.error || '') : ''
  ])]
  const a = el('a', {download:'Cantori-' + room.id + '.md',
    href:URL.createObjectURL(new Blob([lines.join('\n\n')], {type:'text/markdown'}))})
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

function modify(view, m) {
  if (busy || room.id === 'example') return toast(t('请在空闲会议中操作','Open an idle meeting to make changes'))
  const changed = () => {
    confirmed = false
    if (target && !room.members.some(a => a.key === target)) {
      target = ''
      quote = null
    }
    render()
    persist().catch(() => {})
  }
  return m ? view(env, room, m, changed) : view(env, room, changed)
}

function network() {
  const n = room.members.length
  const focus = key=>{
    if (busy || room.id==='example') return
    target = target===key ? '' : key
    confirmed=false
    document.body.classList.remove('team-open')
    render(true)
    $('#prompt').focus({preventScroll:true})
  }
  const map = el('.network',el('.ring'),el('.ring.inner'),
    btn('hub',everyone,()=>focus(''),el('img',{src:'/mark.svg',alt:''})))
  for (const [i,m] of room.members.entries()) {
    const angle = (n===2?0:-90)+360*i/n
    const spoke = el('.spoke'+(target && target!==m.key?'.faded':''))
    spoke.style.setProperty('--angle',angle+'deg')
    const dot = btn('node'+(target===m.key?'.active':''),'@ '+m.name,()=>focus(m.key),avatar(m.harness,m.agent))
    dot.dataset.member = m.key
    spoke.append(dot)
    map.append(spoke)
  }
  return map
}

function indicators() {
  const latest = new Map()
  const waiting = new Set(room.members.map(m=>m.key))
  for (let i=room.messages.length-1; i>=0 && waiting.size; i--) {
    const msg = room.messages[i]
    if (waiting.delete(msg.key)) latest.set(msg.key,msg)
  }
  const states = new Map()
  for (const m of room.members) {
    const reason = blocked(env,m)
    const last = latest.get(m.key)
    const state = reason ? 'blocked' : last?.status || 'idle'
    const failure = refusal(last)
    const note = state==='pending' ? t('发言中…','Responding…') :
      reason || (failure==='fresh' ? t('需要新会话','New session needed') :
        failure ? t('原会话被占用','Thread in use') : '') ||
      (m.continuedFrom && m.harness==='codex' && t('正在分支中继续','Using a branch')) || m.role || m.originTitle || (m.fork ? t('发言时创建分支','Fork on send') : m.session ?
        t('已连接会话','Linked session') : m.model || m.agent || t('默认模型','Default model'))
    states.set(m.key,{state,note})
  }
  for (const dot of document.querySelectorAll('[data-member]')) {
    const current = states.get(dot.dataset.member)
    if (!current) continue
    if (dot.dataset.state!==current.state) dot.dataset.state=current.state
    if (dot.tagName==='SMALL' && dot.textContent!==current.note) dot.textContent=current.note
  }
}

function roster() {
  const demo = room.id==='example'
  const people = room.members.map((m,i) => {
    const info = el('small.cut')
    info.dataset.member=m.key
    const card = btn('member', m.name, () => modify(editMember, m), avatar(m.harness,m.agent),
      el('.grow',el('strong.cut',m.name),info),room.mode==='round'?el('span.count',String(i+1)):icon('sliders',14))
    card.disabled = busy || demo
    return card
  })
  const add = btn('soft.invite', addTitle, () => modify(invite), icon('plus',16), addTitle)
  const label = t('添加历史会话','Add from history')
  const link = btn('soft.invite',label,inviteHistory,icon('link',16),label)
  const mode = btn('rail-mode',modeLabel[room.mode],chooseMode,icon(room.mode,16),
    el('span.grow',modeLabel[room.mode]),icon('down',14))
  add.disabled = link.disabled = busy || room.members.length>=8
  mode.disabled = busy || demo
  const hide = tool('close',t('关闭面板','Close panel'),()=>document.body.classList.remove('team-open'))
  return el('.team-rail',el('.bar.rail-title',el('.line',icon('orbit',17),t('团队编排','Orchestration')),hide),
    people.length ? network() : null,mode,
    el('.rail-caption',t('参会成员','Participants'),el('span.count',String(people.length))),
    el('.members',people),demo ? null : el('.team-actions',add,link),
    el('.rail-note',room.mode==='parallel'?t('同时提问，成员独立回答。','Everyone answers independently.'):
      t('按顺序分享本轮的回复节选。','Share excerpts in speaking order.'),
      demo || !people.length ? null : el('div',t('点击图中成员可单独提问。','Select a node to address one agent.'))))
}

function chooseTarget() {
  const choose = value => { confirmed = false; target = value; close(); render(true); $('#prompt').focus({preventScroll:true}) }
  modal(t('发送给','Send to'), btn('row', everyone, () => choose(''), icon('people'), everyone),
    ...room.members.map(m => btn('row', m.name, () => choose(m.key), avatar(m.harness,m.agent), m.name)))
}

function directoryPicker(field) {
  if (!env.desktop) return null
  const choose = t('选择文件夹…','Choose folder…')
  return btn('soft',choose,()=>{
    const path = window.prompt('cantori:choose-directory',field.value || env.cwd)
    if (path) field.value=path
  },icon('folder',16),choose)
}

function assignProject(m) {
  if (!room.members.includes(m) || busy) return
  const title = t('确认原项目','Locate original project')
  const folder = input('/path/to/project', m.cwd || '', 4096)
  const error = el('small.notice',{role:'alert'})
  const verify = primary(t('验证并关联','Verify and link'),async()=>{
    verify.disabled = true
    error.textContent = ''
    try {
      const {cwd} = await api('native.project',{...m.origin,project:folder.value.trim()})
      if (!verify.isConnected || !$('dialog').open || !room.members.includes(m) || busy) return
      m.cwd = cwd
      if (sameOrigin(room.origin,m.origin)) {
        room.cwd = cwd
        delete room.unassigned
      }
      confirmed = false
      await persist()
      if (verify.isConnected) close()
      render()
    } catch(e) {
      error.textContent = e.message.startsWith('Select the original project') ?
        t('目录不匹配，请选择创建这条对话时的原项目目录。','Select the original folder where you started this chat.') : e.message
    } finally { verify.disabled=false }
  })
  folder.onkeydown = e=>{ if(e.key==='Enter') verify.click() }
  modal(title,el('p',t('Gemini CLI 只记录了项目指纹。输入原项目的完整路径，校验一致后才能在原会话继续。',
    'Gemini CLI saved a project hash. Enter the full path to the original project. Only a matching folder can resume this chat.')),
    folder,directoryPicker(folder),error,el('.bar',el('small',t('验证不会向 Agent 发送消息','Verification sends no messages')),verify))
}

function workdir() {
  const path = input('/path/to/project', room.cwd, 4096)
  modal(t('工作目录','Working directory'), label(t('新建会话的本地目录','Local directory for new sessions'), path),
    directoryPicker(path),el('small',t('已有会话沿用原目录。','Existing sessions retain their original directory.')),
    primary(t('确认','Confirm'), () => {
      if (!path.value.trim()) return
      room.cwd = path.value.trim()
      persist().catch(() => {})
      confirmed = false
      close()
      render()
    }))
}

function chooseMode() {
  const notes = {parallel:t('同时提问，独立回答','Ask everyone independently'),
    round:t('按顺序发言，传递本轮回复节选','In order, with excerpts from earlier replies in this round')}
  modal(t('讨论方式','Discussion mode'), ...Object.keys(modeLabel).map(key =>
    btn('row', modeLabel[key], () => { room.mode = key; confirmed = false; close(); render(true); return persist() },
      icon(key), el('.grow', el('strong',modeLabel[key]), el('small',notes[key])), room.mode === key ? icon('check') : null)))
}

function showSource(ref) {
  reader?.reveal(locate(room,ref))
}

function refreshComposer() {
  const bottom = $('.bottom')
  if (!bottom) return
  const current = $('#prompt')
  const focus = document.activeElement===current
  const start = current.selectionStart, end = current.selectionEnd
  const team = bottom.querySelector('.team-mobile')
  const box = composer(false)
  if (team) box.querySelector('fieldset').prepend(team)
  bottom.querySelector('.composer').replaceWith(box)
  $('.team-rail').replaceWith(roster())
  indicators()
  if (focus) {
    $('#prompt').focus({preventScroll:true})
    $('#prompt').setSelectionRange(start,end)
  }
}

function stageQuote(ref,recipient=target) {
  quote = ref
  target = recipient
  confirmed = false
  refreshComposer()
  $('#prompt').focus({preventScroll:true})
}

function reviewQuote(ref) {
  const others = room.members.filter(m=>m.key!==ref.key)
  const ask = member=>{
    close()
    stageQuote(ref,member.key)
    if (!draft.trim()) {
      const field = $('#prompt')
      field.value = t('请独立复核这段内容，指出可能的遗漏和分歧。','Please review this independently and flag any gaps or disagreements.')
      field.oninput()
      field.select()
    }
  }
  const add = t('邀请新成员复核','Invite a new reviewer')
  modal(t('交给谁复核？','Who should review this?'),
    quotePreview(ref),
    ...others.map(m=>{
      const reason = blocked(env,m)
      const button = btn('row',m.name,()=>ask(m),avatar(m.harness,m.agent),el('span.grow.cut',m.name),
        reason ? el('small',reason) : icon('arrow',15))
      button.disabled = !!reason
      return button
    }),
    busy || room.members.length>=8 ? null : btn('row',add,()=>{
      invite(env,room,()=>{
        const added = room.members.at(-1)
        ask(added)
        persist().catch(()=>{})
      },true)
    },icon('plus'),add),
    el('small',t('仅加入草稿，发送前可以修改。','Added to your draft for review before sending.')))
}

function composer(initial) {
  const prompt = el('textarea', {id:'prompt', rows:initial ? 3 : 2, value:draft, maxLength:40000,
    placeholder:initial ? t('输入会议议题，或粘贴一段代码…','Describe a topic or paste some code…') :
      t('继续讨论，或用 @ 指定成员…','Continue the discussion or use @ to choose an agent…')})
  const send = btn('send', busy ? t('停止','Stop') : t('发送','Send'),
    () => busy ? stop() : submit(), icon(busy ? 'stop' : 'up',20))
  prompt.oninput = () => {
    draft = prompt.value
    send.disabled = !busy && !draft.trim()
  }
  prompt.oninput()
  prompt.onkeydown = e => {
    if (e.isComposing) return
    if (e.key==='Escape' && quote) {
      e.preventDefault()
      stageQuote(null)
      return
    }
    if (e.key === '@' && !prompt.value && !busy) {
      e.preventDefault()
      chooseTarget()
    }
    if (e.key === 'Enter' && !e.shiftKey && !busy) {
      e.preventDefault()
      send.click()
    }
  }
  const recipient = room.members.find(m => m.key === target)?.name || everyone
  const controls = el('fieldset.line', {disabled:busy},
    !initial || target ? btn('soft', recipient, chooseTarget, '@',el('span.cut', recipient), icon('down',13)) : null,
    !target ? btn('soft', modeLabel[room.mode], chooseMode, icon(room.mode,16),
      modeLabel[room.mode], icon('down',13)) : null,
    !initial && !quote && room.messages.some(m => m.status === 'completed') ?
      btn('soft.summary', summarize, askSummary, icon('plan',16), summarize) : null)
  return el('.composer',quote ? quoteChip(quote,showSource,()=>stageQuote(null)) : null,prompt,el('.bar',controls,send))
}

function templates() {
  const choices = [
    ['code', t('代码审查','Code review'), t('审查当前工作区的代码变更。请指出潜在缺陷、影响范围和缺少的测试，暂时不要修改文件。','Review the current changes for bugs, impact and missing tests. Do not edit files.')],
    ['plan', t('方案评审','Design review'), t('从可行性、成本和风险三个角度评审以下方案，并给出改进建议：\n','Review the following plan for feasibility, cost and risk. Suggest improvements.\n')],
    ['idea', t('头脑风暴','Brainstorm'), t('针对以下问题提出三个不同思路，并说明各自的取舍：\n','Suggest three approaches to the following problem and explain the trade-offs.\n')],
  ]
  return el('.templates', choices.map(([key, title, text]) => btn('chip', title, () => {
    const field = $('#prompt')
    field.value = text + draft
    field.oninput()
    field.focus()
  }, icon(key,15),title)))
}

function render(keepScroll = false) {
  sidebar()
  header()
  if (keepScroll && reader && $('.bottom')) {
    refreshComposer()
    // The prompt and earlier replies remain mounted during a new round.
    // Retire recovery actions whose recipient has since received another turn.
    for (const notice of document.querySelectorAll('.messages .recovery')) {
      const msg = room.messages[notice.closest('.answer').dataset.index]
      if (msg) notice.replaceWith(recoveryNotice(room,msg,restorePrompt))
    }
    for (const control of document.querySelectorAll('.refresh-turn,.recover-turn,.retry-turn')) control.disabled = busy
    return
  }
  reader?.dispose()
  reader = null
  const panel = $('#workspace')
  const folder = btn('soft.folder', room.cwd, workdir, icon('folder',16), el('span.cut', shortPath(room.cwd)), icon('down',13))
  const initial = !room.messages.length && !room.members.some(m=>m.origin)
  const demo = room.id==='example'
  const desk = el('.desk')
  panel.className = initial ? 'home' : 'meeting'
  if (initial) {
    desk.replaceChildren(el('.landing',panel.querySelector('.field-art') || field(),
      el('h1',t('今天想讨论什么？','What’s on the agenda?')), folder,composer(true), templates()))
  } else {
    desk.replaceChildren(el('.stream',contextPanel(env,room,reply,transfer,indicators,assignProject),el('.messages')), demo ?
      el('.demo.bar', t('示例会议 · 未调用模型','Demo meeting · no model calls'),primary(newTitle,()=>openRoom())) :
      el('.bottom',composer(false)))
  }
  const agents = btn('soft.team-mobile',t('团队','Team'),()=>document.body.classList.add('team-open'),
    icon('people',16),t('团队','Team')+' · '+room.members.length,icon('right',14))
  if (!demo) desk.querySelector('fieldset').prepend(agents)
  panel.replaceChildren(desk,roster())
  cancelAnimationFrame(messageFrame)
  messageFrame = null
  dirty.clear()
  if (initial) indicators()
  else {
    reader = reading(room,$('.stream'),messageRow)
    indicators()
  }
}

function messageRow(m,old) {
  if (!m.harness) return el('.question', m.to ? el('small',(m.retryOf!=null ? t('重试 · ','Retry · ') : '')+'@ '+m.to) : null,
    m.quote ? quoteChip(m.quote,showSource) : null,el('.bubble', m.text),
    el('.line.message-meta',messageTools(m,quotedText(m.text,m.quote))))
  const pending = m.status === 'pending'
  const more = m.turn && !pending && !['completed','interrupted','failed'].includes(m.status)
  const state = {paused:t('读取暂停','Paused'), unconfirmed:t('发送未确认，请先检查会话','Unconfirmed. Check the session before resending.'),
    interrupted:t('已中断','Interrupted'), failed:t('运行失败','Failed'), unavailable:t('未找到这轮发言','Turn unavailable'),
    cancelled:t('已取消','Cancelled')}[m.status] || m.status
  const action = t('刷新本轮','Refresh turn')
  const scope = room.members.find(member=>member.key===m.key)
  const text = pending ? visibleText(m) : m.text
  let content = old?.querySelector('.content')
  if (content && text) updateReply(content,text,scope,pending)
  else if (text) content = reply(text,scope,pending)
  else content = null
  const status = pending && (m.turn ? text ? t('发言中…','Responding…') : t('思考中…','Thinking…') : t('正在发送…','Sending…'))
  const line = el('.line.message-meta',el('strong.cut', m.name),
    messageTools(m,content ? ()=>visibleText(m) : null),
    status ? el('small.working',status) : null,
    !pending && content ? sourceButton(content) : null)
  const tail = [
    m.status === 'completed' && !m.text ? el('small',t('本轮无文本回复','No text returned')) : null,
    m.gaps ? el('small',t('部分历史已不可用','Some history is unavailable')) : null,
    m.status==='failed' ? failedNotice(room,m,retryTurn) :
    !pending && m.status !== 'completed' ? recoveryNotice(room,m,restorePrompt) || el('.problem', state + (m.error ? ' · ' + m.error : ''),
      m.request ? el('small','request-id  ' + m.request) : null,
      more ? btn('soft.refresh-turn',action, async () => {
        const owner = room
        await read(m)
        if (room!==owner) return
        if (m.status === 'pending') m.status = 'paused'
        queueMessage(m)
        await persist()
      },icon('round',15), action) : null) : null]
  const retry = tail.at(-1)?.querySelector('.refresh-turn,.recover-turn,.retry-turn')
  if (retry) retry.disabled = busy
  if (old) {
    if (content) content.hidden = false
    const body = old.querySelector('.grow')
    const previous = body.firstElementChild
    if (!pending || previous.textContent!==line.textContent) previous.replaceWith(line)
    for (const child of [...body.children].slice(1)) if (child!==content) child.remove()
    if (content && content.parentNode!==body) body.append(content)
    body.append(...tail.filter(Boolean))
    return old
  }
  return el('.answer',avatar(m.harness,m.agent),el('.grow',line,content,tail))
}

// Persistence and agent polling are independent of the display clock. Batch
// only DOM work, so background tabs still complete and save every turn.
const dirty = new Set()
let messageFrame = null

function queueMessage(msg) {
  dirty.add(msg)
  if (messageFrame!==null) return
  messageFrame = requestAnimationFrame(() => {
    messageFrame = null
    reader?.update(dirty)
    indicators()
    dirty.clear()
  })
}

function restorePrompt(prompt,recipient) {
  if (busy || !room.messages.includes(prompt)) return
  if ((draft.trim() || quote) && (prompt.text!==draft || quote!==(prompt.quote || null)))
    return toast(t('请先处理输入框中的草稿。','Save or clear the current draft first.'))
  draft = prompt.text
  stageQuote(prompt.quote || null,recipient)
}

let checking = false

async function retryTurn(msg) {
  if (busy || checking || $('dialog').open) return
  const owner = room
  const source = retrySource(owner,msg)
  if (!source) return
  const {member,prompt} = source
  const revision = owner.revision
  const valid = ()=>owner===room && !busy && owner.revision===revision &&
    retrySource(owner,msg)?.member===member
  let plans
  checking = true
  try {
    await $('.original')?.recheck?.(member)
    plans = await recoveryPlans(owner,[member])
  } finally { checking = false }
  if (!valid() || $('dialog').open) return
  const reason = blocked(env,member)
  if (reason) return toast(member.name+' · '+reason)

  const history = excerpts(source.context)
  const question = quotedText(prompt.text,prompt.quote)
  const warning = retryWarning(msg)
  const plan = plans.get(member)
  const title = t('仅重试 ','Retry only ')+member.name
  modal(title,
    el('p.retry-question',question),
    member.role ? el('details.retry-context',
      el('summary',t('当前角色说明','Current role instructions')),el('pre',member.role)) : null,
    history ? el('details.retry-context',
      el('summary',t('随问题发送的原讨论节选','Original discussion excerpts to include')),el('pre',history)) : null,
    el('small.cut',{title:member.cwd || owner.cwd},member.cwd || owner.cwd),
    plan?.control, warning ? el('p.retry-warning',warning) : null,
    member.harness==='codex' ? el('small',t('Codex 具有完整访问权限，无需逐次审批。',
      'Codex has full access without approval prompts.')) : null,
    el('small',t('原任务可能已执行部分操作。重试会再次调用此成员，可能改动文件或产生费用。',
      'Some steps may already have run. Retrying this agent can change files or incur charges.')),
    el('.bar',btn('soft',t('取消','Cancel'),close,t('取消','Cancel')),
      primary(t('确认重试','Confirm retry'),()=>{
        close()
        if (!valid() || blocked(env,member)) return toast(t('会话已变化，请重新检查。','The conversation changed. Check it again.'))
        return runRound(prompt.text,!!prompt.summary,[member],plans,{...source,history})
      })))
}

async function submit(text = draft, summary = false) {
  if (!text.trim() || busy || checking) return
  if (quotedText(text,summary ? null : quote).length>40000) return toast(t('请缩短到 40,000 字符内','Limit the message to 40,000 characters'))
  if (!room.members.length) return modify(invite)
  const intended = room.members.filter(m=>!target || m.key===target)
  const owner = room, to = target, ref = quote
  const panel = $('.original')
  let plans
  checking = true
  try {
    await Promise.all(intended.map(m=>panel?.recheck?.(m)))
    plans = await recoveryPlans(owner,intended)
  } finally { checking = false }
  if (owner!==room || busy || to!==target || quote!==ref || (!summary && text!==draft) || $('dialog').open ||
      intended.some(m=>!room.members.includes(m))) return
  const recipients = intended.filter(m=>!blocked(env,m))
  const inactive = intended.filter(m=>blocked(env,m))
  if (!recipients.length) {
    return modal(t('部分原会话暂不可用','Some conversations are unavailable'),
      ...inactive.map(m=>el('.line',avatar(m.harness,m.agent),el('.grow',m.name,el('small',blocked(env,m))))),
      el('p',t('可在原对话下方带节选新开会话，或连接后刷新。','Start a new chat with an excerpt below the original thread, or reconnect and refresh.')),
      primary(t('返回','Back'),close))
  }
  if (!confirmed || inactive.length || plans.size) {
    const start = inactive.length ? t('仅向可用成员发送','Send to available agents only') : t('确认发送','Confirm and send')
    modal(t('确认会议设置','Review meeting'), el('code',room.cwd),
      quote && !summary ? el('div',el('small',quote.from),quotePreview(quote)) : null,
      ...inactive.map(m=>el('.notice',t('本轮跳过 ','Skipping ')+m.name+' · '+blocked(env,m))),
      ...recipients.map(m => el('.line', avatar(m.harness,m.agent),el('.grow',el('strong',m.name),
        el('small', [names[m.harness]!==m.name && names[m.harness], m.agent, m.originTitle, m.model, m['permission-mode'],
          m.cwd!==room.cwd && m.cwd].filter(Boolean).join(' · ')),
        plans.get(m)?.control))),
      el('p',modeLabel[room.mode] + ' · ' + (room.mode === 'round' ?
        t('后续成员会收到本轮前面成员的回复节选。','Later members receive excerpts from earlier replies in this round.') :
        t('每位成员独立回答。','Each participant responds independently.'))),
      el('small',t('将使用本地 CLI 的权限，可能改动文件并产生费用。Codex 具有完整访问权限，无需逐次审批。会议以明文保存在本机。',
        'Uses CLI permissions. Agents may edit files and incur charges. Codex has full access without approval prompts. Meeting history is saved locally in plain text.')),
      primary(start, () => { close(); confirmed = !inactive.length && !plans.size; return runRound(text, summary, recipients, plans) }))
    return
  }
  return runRound(text, summary, recipients)
}

function askSummary() {
  modal(summarize, el('p',t('选择一位成员，将最近的议题与回复节选发送给它，整理共识、分歧与行动项。','Choose a participant to receive excerpts from recent questions and replies and summarize decisions, disagreements and next steps.')),
    ...room.members.map(m => btn('row',m.name,() => {
      close()
      target = m.key
      confirmed = false
      return submit(t('请总结讨论共识、未决问题和后续行动项。','Summarize decisions, open questions and action items.'),true)
    },avatar(m.harness,m.agent),m.name)))
}

function excerpts(rows) {
  return rows.filter(m => m.text && (!m.harness || m.status === 'completed'))
    .slice(-16).map(m => (m.name || 'Host') + ':\n' + quotedText(m.text,m.quote).slice(0,3000)).join('\n\n')
}

async function read(msg) {
  const {harness, session, turn} = msg
  const data = await api('read', {harness, session, turn, provider:msg.provider})
  msg.text = data.text
  msg.error = data.error ? (data.error.message || String(data.error)) : ''
  msg.gaps = data.gaps
  if (msg.status==='pending' && data.status==='completed') msg.receivedAt = Date.now()
  msg.status = ['inProgress','running','starting','queued','active'].includes(data.status) ? 'pending' : data.status
}

async function interrupt(msg) {
  await api('interrupt', {provider:msg.provider,session:msg.session, harness:msg.harness, turn:msg.turn, request:id()})
}

async function stop() {
  if (stopping) return
  stopping = true
  for (const msg of live) {
    if (msg.turn && msg.status === 'pending') interrupt(msg).catch(e => toast(e.message))
  }
}

async function deliver(m, text, context, route) {
  const msg = {key:m.key, harness:m.harness, name:m.name, agent:m.agent, time:Date.now(), request:id(), status:'pending'}
  room.messages.push(msg)
  live.add(msg)
  queueMessage(msg)
  try {
    await persist()
    if (stopping) { msg.status = 'cancelled'; return }
    const message = [m.role, context && t('以下是讨论记录节选，仅供参考：','Discussion excerpts for reference:') + '\n' + context,
      text].filter(Boolean).join('\n\n')
    if (m.origin && !m.session) {
      const binding = await api('native.bind',{...m.origin,project:m.cwd || ''})
      if (!binding.session || binding.harness !== m.harness) throw new Error('Invalid native binding')
      Object.assign(m,binding)
      await persist()
      if (stopping) { msg.status = 'cancelled'; return }
    }
    if (route==='fork') {
      msg.operation = 'branch'
      msg.attemptedSession = m.session
      await branch(m,persist)
      if (stopping) { msg.status = 'cancelled'; return }
    }
    const fresh = route==='fresh'
    const action = fresh ? 'create' : m.fork ? 'fork' : m.session ? 'send' : 'create'
    const spec = fresh ? {harness:'agy',backend:'cli',model:m.model,effort:m.effort,'permission-mode':m['permission-mode']} : m
    msg.operation = action
    if (action==='send') msg.attemptedSession = m.session
    if (spec.provider) msg.provider = spec.provider
    const receipt = await api(action, {...spec, message, title:room.title.slice(0,80) + ' · ' + m.name,
      cwd:m.cwd || room.cwd, request:msg.request})
    msg.session = receipt.sessionId || receipt.threadId || (action === 'send' ? m.session : null)
    msg.turn = receipt.turnId
    if (!msg.turn || !msg.session) throw new Error(t('缺少回合凭据，请先检查会话。','Missing receipt. Check the session before resending.'))
    if (fresh) {
      if (msg.session===m.session) throw new Error(t('无法确认新会话','Could not confirm the new session'))
      m.continuedFrom = m.session
      m.backend = 'cli'
    }
    m.session = msg.session
    m.fork = false
    if (!m.origin) m.cwd ||= room.cwd
    queueMessage(msg)
    if (stopping) await interrupt(msg).catch(e => toast(e.message))
    await persist()
    await followTurn(msg,receipt,read,queueMessage)
  } catch (error) {
    msg.status = msg.turn ? 'paused' : 'unconfirmed'
    msg.error = error.message
  } finally {
    live.delete(msg)
    queueMessage(msg)
    await persist()
  }
}

async function runRound(text, summary, members, plans=new Map(), retry=null) {
  if (busy || !text.trim()) return
  ++opening
  if (!members.length) return
  // A retry must not consume the composer's draft, quote or recipient.
  const history = retry ? retry.history : summary ? excerpts(room.messages) : ''
  const ref = retry ? retry.prompt.quote : summary ? null : quote
  if (!summary && !retry) { draft = ''; quote = null }
  busy = true
  stopping = false
  room.title ||= text.trim().split('\n')[0].slice(0, 56)
  const to = retry || target || members.length!==room.members.length ? members.map(m=>m.name).join(', ') : ''
  room.messages.push({text, to, time:Date.now(), mode:retry?.mode || room.mode,
    ...(retry ? {retryOf:retry.index} : {}), ...(summary ? {summary:true} : {}), ...(ref ? {quote:ref} : {})})
  text = quotedText(text,ref)
  const offset = room.messages.length
  render()
  try {
    if (retry) {
      await deliver(retry.member,text,history,plans.get(retry.member)?.route())
    } else if (room.mode === 'round') {
      for (const m of members) {
        if (stopping) break
        await deliver(m, text, history || excerpts(room.messages.slice(offset)),plans.get(m)?.route())
      }
    } else {
      const results = await Promise.allSettled(members.map(m => deliver(m, text, history,plans.get(m)?.route())))
      for (const r of results) if (r.status === 'rejected') toast(r.reason.message)
    }
  } finally {
    busy = false
    render(true)
  }
}

async function start() {
  env = await api('init')
  applyTheme(env.theme)
  if (env.desktop) {
    window.cantoriCheckUpdates = ()=>checkUpdates(env)
    window.cantoriCanRestart = async () => {
      if (busy || draft.trim() || quote) return false
      const pending = saves
      const saved = await Promise.race([pending.then(()=>true), new Promise(resolve=>setTimeout(()=>resolve(false),3000))])
      return saved && pending === saves && !busy && !draft.trim() && !quote
    }
  }
  const current = sessionStorage.current ?? env.lastRoom
  historyRows = await api('history')
  const restore = records().some(r=>r.id===current) ? current : ''
  try { await openRoom(restore,false) } catch (e) {
    if (!restore) throw e
    await openRoom('',false)
    toast(e.message)
  }
  if (sessionStorage.languageDraft) {
    const saved = JSON.parse(sessionStorage.languageDraft)
    delete sessionStorage.languageDraft
    draft = saved.draft
    target = saved.target
    quote = saved.quote || null
    if (saved.setup) room = saved.setup
    render()
  }
  if (!env.welcomed) browse(true)
  else discover()
  selectionTools(()=>room,ref=>stageQuote(ref),reviewQuote)
  window.addEventListener('focus',()=>{
    if (!busy && !$('.onboarding') && Date.now()-scannedAt>15000 && env.followed.length) discover()
  })
  document.addEventListener('keydown', e => {
    if ($('dialog').open || $('.onboarding')) return
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase()==='f' && reader) {
      e.preventDefault()
      reader.find()
    } else if (e.key==='Escape' && reader?.closeFind()) {
      e.preventDefault()
    } else if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault()
      meetingSearch(records(),openRoom)
    } else if (e.altKey && e.code === 'KeyN') {
      e.preventDefault()
      openRoom()
    }
  })
  $('main').addEventListener('click', event => {
    document.body.classList.remove('show')
    if (event.target.closest('.desk')) document.body.classList.remove('team-open')
  }, true)
}

start().catch(error => $('#workspace').replaceChildren(el('p.problem',error.message)))
