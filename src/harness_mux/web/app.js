import { $, api, avatar, btn, clock, close, copy, el, icon, id, input, label, modal,
  names, primary, shortPath, t, toast, tool, select } from './ui.js'
import { bus, commands, editMember, guide, invite, meetingSearch, member, sessions } from './views.js'

const newTitle = t('新会议','New meeting')
const addTitle = t('邀请 Agent','Invite agent')
const settingsTitle = t('本机环境','Local environment')
const everyone = t('所有成员','Everyone')
const modeLabel = {parallel:t('并行讨论','Parallel'), round:t('圆桌讨论','Roundtable')}
const summarize = t('总结会议','Summarize')
const demoTitle = t('如何缩短首屏加载时间？','How can we speed up first paint?')
const records = () => [...historyRows, {id:'example', title:demoTitle}]
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
const narrow = () => matchMedia('(max-width: 760px)').matches
let opening = 0
let env, room, historyRows = [], draft = '', target = '', busy = false, stopping = false, confirmed = false
let saves = Promise.resolve()
const live = new Set()

function fresh() {
  const installed = Object.keys(names).filter(key => env.drivers[key].installed).slice(0, 3)
  return {id:id(), title:'', members:installed.map(key => {
    const m = member(key)
    if (key === 'acp') m.agent = env.drivers[key].installedProfiles?.[0] || ''
    return m
  }), messages:[], cwd:env.cwd, mode:'parallel', revision:0}
}

function example() {
  const members = ['codex','claude','agy'].map(member)
  const answers = [
    t('先测量，再决定改什么。我会录一次慢速网络下的加载过程，找到最大的可见元素，检查它是否在等待脚本执行。',
      'I’d start with a trace on a slow network. Identify the largest visible element and check whether it waits for JavaScript.'),
    t('如果首屏大图是瓶颈，直接在 HTML 中声明它并提供响应式尺寸。首屏以外的图片可以延迟加载。',
      'If the hero image is the bottleneck, put it in the HTML and provide responsive sizes. Lazy-load images below the fold.'),
    t('建议用同一台设备、同一网络各测五次，比较修改前后的中位数，同时检查页面布局有没有跳动。',
      'Run five tests on the same device and connection. Compare medians before and after the change and check for layout shifts.'),
  ]
  return {...fresh(), id:'example', title:demoTitle, members, mode:'round',
    messages:[{text:demoTitle}, ...members.map((m,i) => ({name:m.name, harness:m.harness, key:m.key,
      text:answers[i], status:'completed'}))]}
}

async function refreshHistory() {
  historyRows = await api('history')
  sidebar()
}

// Serialize optimistic revisions even when several agents finish together.
function persist() {
  const r = room
  if (!r.title || r.id === 'example') return Promise.resolve()
  const job = saves.then(async () => {
    const saved = await api('save', {id:r.id, revision:r.revision, room:r})
    r.revision = saved.revision
    if (r === room) sessionStorage.current = r.id
    historyRows = [{id:r.id, title:r.title}, ...historyRows.filter(row => row.id !== r.id)]
    sidebar()
  })
  saves = job.catch(error => toast(error.message))
  return job
}

async function openRoom(key) {
  if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
  const ticket = ++opening
  await saves
  if (busy || ticket !== opening) return
  if (key === 'example') room = example()
  else if (!key) room = fresh()
  else {
    const record = await api('load', {id:key})
    if (busy || ticket !== opening) return
    room = {...record.room, id:record.id, revision:record.revision}
    // Never resume dispatching messages on page load.
    for (const msg of room.messages) {
      if (msg.status === 'pending') msg.status = msg.turn ? 'paused' : 'unconfirmed'
    }
  }
  sessionStorage.current = key || ''
  draft = target = ''
  confirmed = false
  document.body.classList.remove('show')
  render()
}

function nav(key, title, action, extra) {
  return btn('nav', title, action, icon(key), title, extra)
}

function sidebar() {
  const aside = $('aside')
  const title = t('搜索会议','Search meetings')
  const rows = records().map(r => btn('nav.recent' + (r.id === room.id ? '.selected' : ''), r.title,
    () => openRoom(r.id), icon('chat', 16), el('span.cut', r.title),
    r.id === 'example' ? el('span.tag', t('示例','Demo')) : null))
  aside.replaceChildren(
    el('.bar.brand', el('.line', el('span.logo', icon('mark', 22)), 'Harness Mux'),
      tool('menu',t('收起侧栏','Hide sidebar'), toggle)),
    btn('new', newTitle, () => openRoom(), icon('plus'), newTitle, el('kbd','⌥ N')),
    nav('search', title, () => meetingSearch(records(), openRoom), el('kbd', '⌘ K')),
    nav('history', t('本机会话','Sessions'), () => modify(sessions)),
    nav('inbox', t('协作消息','Messages'), bus),
    nav('terminal', t('命令参考','CLI reference'), commands),
    el('.caption',t('最近会议','Recent meetings')), el('.recents',rows),
    nav('book', t('快速上手','Quick start'), guide),
    el('.foot', btn('nav', settingsTitle, settings, icon('monitor'), el('.grow', settingsTitle,
      el('small', Object.values(env.drivers).filter(d => d.installed).length + t(' 个可用 Agent',' agents detected'))),
    icon('sliders', 16))))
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
  modal(settingsTitle, el('small', 'hmux ' + env.version + ' · ' + env.cwd),
    ...Object.entries(names).map(([key, name]) => el('.line', avatar(key), el('.grow',name),
      env.drivers[key].installed ? el('span.ok', t('已检测','Detected')) : el('small', t('未检测到','Missing')))),
    el('small', t('检测结果仅代表找到可执行文件，不代表已登录。','Detection checks for executables, not sign-in status.')),
    el('.line',reports,btn('soft',inspect,show,inspect)), output,
    el('.bar', btn('soft', check, async () => { env = await api('init'); settings(); sidebar() },
      icon('round', 16), check), primary(t('快速上手','Quick start'), guide)))
}

function header() {
  const demo = room.id === 'example'
  const lang = t('EN','中文')
  const dark = document.body.classList.contains('dark')
  const switchLanguage = async () => {
    if (busy) return toast(t('请先结束当前发言','Finish the current round first'))
    sessionStorage.languageDraft = JSON.stringify({draft, target, setup:room.title ? null : room})
    sessionStorage.language = t('en','zh')
    sessionStorage.current = room.title ? room.id : ''
    await saves
    location.reload()
  }
  const rename = t('重命名','Rename')
  const remove = t('删除会议','Delete meeting')
  $('header').replaceChildren(
    el('.line.grow', tool('menu', t('展开侧栏','Show sidebar'), toggle),
      el('strong.cut', room.title || newTitle),
      room.title && !demo ? tool('edit', rename, () => {
        const title = input(rename, room.title)
        modal(rename, title, primary(t('保存','Save'), async () => {
          if (!title.value.trim()) return
          room.title = title.value.trim()
          close()
          header()
          await persist()
        }))
      }) : null),
    room.title && !demo && !busy ? tool('folder', room.cwd, workdir) : '',
    room.title ? tool('download', t('导出 Markdown','Export Markdown'), exportNotes) : '',
    room.title && !demo && !busy ? tool('trash', remove, async () => {
      if (!confirm(t('删除本地会议记录？CLI 会话将保留。','Delete this meeting? Keeps all CLI sessions.'))) return
      await saves
      await api('delete', {id:room.id, revision:room.revision})
      await openRoom()
      await refreshHistory()
    }) : '',
    el('.line.utilities', btn('lang', lang, switchLanguage, lang),
      tool(dark ? 'sun' : 'moon', t('切换外观','Toggle appearance'), () => {
        sessionStorage.theme = document.body.classList.toggle('dark') ? 'dark' : 'light'
        header()
      })))
}

function exportNotes() {
  const lines = ['# ' + room.title, ...room.messages.flatMap(m => [
    '## ' + (m.name || t('你','You')) + (m.to ? ' → ' + m.to : ''),
    m.text || '', m.status && m.status !== 'completed' ? '[' + m.status + '] ' + (m.error || '') : ''
  ])]
  const a = el('a', {download:'hmux-' + room.id + '.md',
    href:URL.createObjectURL(new Blob([lines.join('\n\n')], {type:'text/markdown'}))})
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

function modify(view, m) {
  if (busy || room.id === 'example') return toast(t('请在空闲会议中操作','Open an idle meeting to make changes'))
  const changed = () => {
    confirmed = false
    if (!room.members.some(a => a.key === target)) target = ''
    render()
    persist().catch(() => {})
  }
  return m ? view(env, room, m, changed) : view(env, room, changed)
}

function roster(compact) {
  const people = room.members.map(m => {
    const info = m.role || (m.fork ? t('发言时创建分支','Fork on send') : m.session ?
      t('已连接会话','Linked session') : m.model || m.agent || t('默认模型','Default model'))
    const card = btn('member', m.name, () => modify(editMember, m), avatar(m.harness),
      el('.grow',el('strong.cut',m.name),el('small.cut', info)),icon('down',14))
    card.disabled = busy
    return card
  })
  const add = btn('soft.invite', addTitle, () => modify(invite), icon('plus',16), addTitle)
  add.disabled = busy || room.members.length >= 8
  if (!people.length) people.push(btn('empty', addTitle, () => modify(invite),icon('invite'),
    t('邀请第一位成员，或从已有会话中选择','Invite an agent or choose an existing session')))
  return el(compact ? '.roster.compact' : '.roster', el('.bar', el('strong',t('参会成员','Participants'),
    el('span.count', String(people.length))), add), el('.members',people))
}

function chooseTarget() {
  const choose = value => { target = value; close(); render(); $('#prompt').focus() }
  modal(t('发送给','Send to'), btn('row', everyone, () => choose(''), icon('people'), everyone),
    ...room.members.map(m => btn('row', m.name, () => choose(m.key), avatar(m.harness), m.name)))
}

function workdir() {
  const path = input('/path/to/project', room.cwd, 4096)
  modal(t('工作目录','Working directory'), label(t('新建会话的本地目录','Local directory for new sessions'), path),
    el('small',t('已有会话沿用原目录。','Existing sessions retain their original directory.')),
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
    btn('row', modeLabel[key], () => { room.mode = key; confirmed = false; close(); render() },
      icon(key), el('.grow', el('strong',modeLabel[key]), el('small',notes[key])), room.mode === key ? icon('check') : null)))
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
    if (e.key === '@' && !initial && !prompt.value && !busy) {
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
    !initial ? btn('soft', recipient, chooseTarget, '@',el('span.cut', recipient), icon('down',13)) : null,
    !target ? btn('soft', modeLabel[room.mode], chooseMode, icon(room.mode,16),
      modeLabel[room.mode], icon('down',13)) : null,
    !initial && room.messages.some(m => m.status === 'completed') ?
      btn('soft.summary', summarize, askSummary, icon('plan',16), summarize) : null)
  return el('.composer',prompt,el('.bar',controls,send))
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

function render() {
  sidebar()
  header()
  const panel = $('#workspace')
  const folder = btn('soft.folder', room.cwd, workdir, icon('folder',16), el('span.cut', shortPath(room.cwd)), icon('down',13))
  if (!room.messages.length) {
    panel.className = 'home'
    panel.replaceChildren(el('.landing',
      el('img.hero',{src:'/room.svg', alt:''}),
      el('h1',t('今天想讨论什么？','What’s on the agenda?')), folder,
      composer(true), templates(), roster(false)))
  } else {
    const demo = room.id === 'example'
    panel.className = 'meeting'
    panel.replaceChildren(el('.stream',el('.messages')), demo ?
      el('.demo.bar', t('示例会议 · 未调用模型','Demo meeting · no model calls'),primary(newTitle,()=>openRoom())) :
      el('.bottom', roster(true),composer(false)))
    messages(true)
  }
}

// Treat replies as untrusted text. Only style headings, emphasis and code.
function reply(text) {
  const content = el('.content')
  const lines = text.split('\n')
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (line.startsWith('```')) {
      const code = []
      while (++i < lines.length && !lines[i].startsWith('```')) code.push(lines[i])
      const source = code.join('\n')
      content.append(el('.snippet', el('.bar', el('small', line.slice(3)), copy(source)), el('pre', source)))
    } else {
      const heading = /^#{1,6}\s+/.test(line)
      const block = el(heading ? 'h3' : 'div')
      for (const part of line.replace(/^#{1,6}\s+/, '').split(/(\x60[^\x60]+\x60|\*\*[^*]+\*\*)/g)) {
        if (part.startsWith('**') && part.endsWith('**') && part.length > 4) block.append(el('strong',part.slice(2,-2)))
        else if (part.startsWith('`') && part.endsWith('`') && part.length > 2) block.append(el('code',part.slice(1,-1)))
        else block.append(part)
      }
      if (!line) block.append(el('br'))
      content.append(block)
    }
  }
  return content
}

function messages(force = false) {
  const stream = $('.stream')
  if (!stream) return
  const stick = force || stream.scrollHeight - stream.scrollTop - stream.clientHeight < 90
  const rows = room.messages.map(m => {
    if (!m.harness) return el('.question', m.to ? el('small', '@ ' + m.to) : null, el('.bubble', m.text))
    const pending = m.status === 'pending'
    const more = m.turn && !pending && !['completed','interrupted','failed'].includes(m.status)
    const state = {paused:t('读取暂停','Paused'), unconfirmed:t('发送未确认，请先检查会话','Unconfirmed. Check the session before resending.'),
      interrupted:t('已中断','Interrupted'), failed:t('运行失败','Failed'), unavailable:t('未找到这轮发言','Turn unavailable'),
      cancelled:t('已取消','Cancelled')}[m.status] || m.status
    const action = t('刷新本轮','Refresh turn')
    return el('.answer',avatar(m.harness),el('.grow',
      el('.line',el('strong.cut', m.name),m.time ? el('small',clock(m.time)) : null,
        pending ? el('small.working', m.turn ? t('思考中…','Thinking…') : t('正在发送…','Sending…')) : null,
        m.text ? copy(m.text) : null),
      m.text ? reply(m.text) : null,
      m.status === 'completed' && !m.text ? el('small',t('本轮无文本回复','No text returned')) : null,
      m.gaps ? el('small',t('部分历史已不可用','Some history is unavailable')) : null,
      !pending && m.status !== 'completed' ? el('.problem', state + (m.error ? ' · ' + m.error : ''),
        m.request ? el('small','request-id  ' + m.request) : null,
        more && !busy ? btn('soft',action, async () => {
          await read(m)
          if (m.status === 'pending') m.status = 'paused'
          messages()
          await persist()
        },icon('round',15), action) : null) : null))
  })
  $('.messages').replaceChildren(...rows)
  if (stick) stream.scrollTop = stream.scrollHeight
}

function submit(text = draft, summary = false) {
  if (!text.trim() || busy) return
  if (!room.members.length) return modify(invite)
  if (!confirmed) {
    const start = t('确认发送','Confirm and send')
    modal(t('确认会议设置','Review meeting'), el('code',room.cwd),
      ...room.members.map(m => el('.line', avatar(m.harness),el('.grow',el('strong',m.name),
        el('small', [names[m.harness], m.model, m['permission-mode'], m.cwd].filter(Boolean).join(' · '))))),
      el('p',modeLabel[room.mode] + ' · ' + (room.mode === 'round' ?
        t('后续成员会收到本轮前面成员的回复节选。','Later members receive excerpts from earlier replies in this round.') :
        t('每位成员独立回答。','Each participant responds independently.'))),
      el('small',t('将使用本地 CLI 的权限，可能改动文件并产生费用。Codex 具有完整访问权限，无需逐次审批。会议以明文保存在本机。',
        'Uses CLI permissions. Agents may edit files and incur charges. Codex has full access without approval prompts. Meeting history is saved locally in plain text.')),
      primary(start, () => { close(); confirmed = true; return runRound(text, summary) }))
    return
  }
  return runRound(text, summary)
}

function askSummary() {
  modal(summarize, el('p',t('选择一位成员，将最近的议题与回复节选发送给它，整理共识、分歧与行动项。','Choose a participant to receive excerpts from recent questions and replies and summarize decisions, disagreements and next steps.')),
    ...room.members.map(m => btn('row',m.name,() => {
      close()
      target = m.key
      return submit(t('请总结讨论共识、未决问题和后续行动项。','Summarize decisions, open questions and action items.'),true)
    },avatar(m.harness),m.name)))
}

function excerpts(rows) {
  return rows.filter(m => m.text && (!m.harness || m.status === 'completed'))
    .slice(-16).map(m => (m.name || 'Host') + ':\n' + m.text.slice(0,3000)).join('\n\n')
}

async function read(msg) {
  const {harness, session, turn} = msg
  const data = await api('read', {harness, session, turn})
  msg.text = data.text
  msg.error = data.error ? (data.error.message || String(data.error)) : ''
  msg.gaps = data.gaps
  msg.status = ['inProgress','running','starting','queued','active'].includes(data.status) ? 'pending' : data.status
}

async function interrupt(msg) {
  await api('interrupt', {session:msg.session, harness:msg.harness, turn:msg.turn, request:id()})
}

async function stop() {
  if (stopping) return
  stopping = true
  for (const msg of live) {
    if (msg.turn && msg.status === 'pending') interrupt(msg).catch(e => toast(e.message))
  }
}

async function deliver(m, text, context) {
  const msg = {key:m.key, harness:m.harness, name:m.name, time:Date.now(), request:id(), status:'pending'}
  room.messages.push(msg)
  live.add(msg)
  messages(true)
  try {
    await persist()
    if (stopping) { msg.status = 'cancelled'; return }
    const message = [m.role, context && t('以下是讨论记录节选，仅供参考：','Discussion excerpts for reference:') + '\n' + context,
      text].filter(Boolean).join('\n\n')
    const action = m.fork ? 'fork' : m.session ? 'send' : 'create'
    const receipt = await api(action, {...m, message, title:room.title.slice(0,80) + ' · ' + m.name,
      cwd:room.cwd, request:msg.request})
    msg.session = receipt.sessionId || receipt.threadId || (action === 'send' ? m.session : null)
    msg.turn = receipt.turnId
    if (!msg.turn || !msg.session) throw new Error(t('缺少回合凭据，请先检查会话。','Missing receipt. Check the session before resending.'))
    m.session = msg.session
    m.fork = false
    m.cwd ||= room.cwd
    messages()
    if (stopping) await interrupt(msg).catch(e => toast(e.message))
    await persist()
    for (let i = 0; i < 1800; i++) {
      await delay(i < 2 ? 600 : 2000)
      const prior = msg.text
      await read(msg)
      if (msg.status === 'unavailable' && i < 3) msg.status = 'pending'
      if (msg.status !== 'pending') return
      if (prior !== msg.text) messages()
    }
    msg.status = 'paused'
  } catch (error) {
    msg.status = msg.turn ? 'paused' : 'unconfirmed'
    msg.error = error.message
  } finally {
    live.delete(msg)
    messages()
    await persist()
  }
}

async function runRound(text, summary = false) {
  if (busy || !text.trim()) return
  ++opening
  const members = room.members.filter(m => !target || m.key === target)
  if (!members.length) return
  const history = summary ? excerpts(room.messages) : ''
  if (!summary) draft = ''
  busy = true
  stopping = false
  room.title ||= text.trim().split('\n')[0].slice(0, 56)
  room.messages.push({text, to:target ? members[0].name : '', time:Date.now()})
  const offset = room.messages.length
  render()
  try {
    if (room.mode === 'round') {
      for (const m of members) {
        if (stopping) break
        await deliver(m, text, history || excerpts(room.messages.slice(offset)))
      }
    } else {
      const results = await Promise.allSettled(members.map(m => deliver(m, text, history)))
      for (const r of results) if (r.status === 'rejected') toast(r.reason.message)
    }
  } finally {
    busy = false
    render()
  }
}

async function start() {
  document.body.classList.toggle('dark', sessionStorage.theme === 'dark')
  env = await api('init')
  const current = sessionStorage.current
  historyRows = await api('history')
  await openRoom(records().some(r => r.id === current) ? current : '')
  if (sessionStorage.languageDraft) {
    const saved = JSON.parse(sessionStorage.languageDraft)
    delete sessionStorage.languageDraft
    draft = saved.draft
    target = saved.target
    if (saved.setup) room = saved.setup
    render()
  }
  document.addEventListener('keydown', e => {
    if ($('dialog').open) return
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault()
      meetingSearch(records(),openRoom)
    } else if (e.altKey && e.code === 'KeyN') {
      e.preventDefault()
      openRoom()
    }
  })
  $('main').addEventListener('click', () => document.body.classList.remove('show'), true)
}

start().catch(error => $('#workspace').replaceChildren(el('p.problem',error.message)))
