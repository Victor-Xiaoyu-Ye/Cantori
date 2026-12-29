import { api, avatar, btn, close, el, icon, messageTools, modal, names, t, tool } from './ui.js'
import { sourceButton } from './reply.js'
import {availability, sourceLabel} from './welcome.js'

const records = new WeakMap()
const selected = new WeakMap()
const pending = t('正在读取会话…','Reading conversation…')

export function blocked(env, m) {
  if (!m.origin || (m.continuedFrom && m.session)) return ''
  const cached = records.get(m)
  if (cached?.error) return cached.error
  if (!cached?.data) return pending
  const data = cached.data
  return availability(env,data.needsProject && m.cwd ? {...data,cwd:m.cwd} : data)
}

// Keep the native text out of the serialized room and its Markdown export.
function readOriginal(m, ready) {
  const state = {}
  records.set(m, state)
  state.promise = api('native.preview',m.origin).then(result=>{ state.data = result })
    .catch(e=>{ state.error = e.message }).finally(()=>{ delete state.promise; ready(m) })
}

export const originals = member => records.get(member)?.data?.messages || []

export function contextPanel(env, room, reply, transfer, update, assignProject) {
  const people = room.members.filter(m=>m.origin)
  const panel = el('.original')
  if (!people.length) return panel
  const tabs = el('.thread-tabs')
  const timeline = el('.transcript')
  const firstSend = room.messages[0]?.time
  let expanded = false
  let current = selected.get(room)
  if (!people.includes(current)) current = people[0]

  function drawTabs() {
    tabs.replaceChildren(...people.map(p=>btn('thread'+(p===current?'.active':''),p.originTitle,()=>{
      current=p
      selected.set(room,p)
      draw(true)
    },avatar(p.harness,p.agent),el('span.cut',p.name),
    blocked(env,p) && records.get(p)?.data ? icon('alert',14) : null)))
  }

  function draw(scroll = false) {
    if (!panel.isConnected && scroll) return
    const m = current
    const record = records.get(m)?.data
    const reason = blocked(env,m)
    drawTabs()
    const source = sourceLabel({source:m.harness,agent:m.agent}) + (m.harness==='agy' && record?.backend ? ' ' + record.backend.toUpperCase() : '')
    // Native turns can also arrive from another client after the first meeting.
    // Keep the complete preview in its own foldout, separate from the meeting log.
    const rows = record?.messages || []
    const details = el('details.history-block',{open:!firstSend || expanded},
      el('summary',el('span.cut',{title:m.originTitle},m.originTitle),
        el('small',record ? source + ' · ' + rows.length : source)))
    details.ontoggle = ()=>{ if (details.isConnected) expanded=details.open }
    const notice = el('.context-tools.bar')
    const status = m.continuedFrom && m.session ?
      t('保留原对话，当前使用新会话','Original history kept. Messaging the new session.') :
      reason || t('沿用原会话上下文','Resume with original context')
    notice.append(el('.line',icon(reason?'alert':'link',14),status))
    if (record?.needsProject && !m.session) {
      const locate = m.cwd ? t('更改目录','Change folder') : t('确认原项目','Locate original project')
      notice.append(btn('soft',locate,()=>assignProject(m),icon('folder',15),locate))
    }
    if (rows.length) {
      const label = room.members.length>1 ? t('分享节选…','Share excerpt…') : t('带节选新开会话','New chat with excerpt')
      notice.append(btn('soft',label,()=>transfer(m,rows),icon('split',15),label))
    }
    if (record) {
      if (firstSend) details.append(el('small',t('原对话也会包含从本会议发送的消息。','The native thread may also include messages sent from this meeting.')))
      if (record.truncated) details.append(el('small',t('仅显示最近的可用节选','Showing recent excerpts')))
      if (!rows.length) details.append(el('small',t('未找到可预览文本','No text available to preview')))
      // Leave collapsed history as text until opened, especially in a team.
      const populate = ()=>{
        if (details.querySelector('[data-original]')) return
        rows.forEach((msg,index)=>{
          const content = msg.role==='user' ? null : reply(msg.text,m)
          const row = content ? el('.answer',avatar(m.harness,m.agent),el('.grow',
            el('.line.message-meta',el('strong.cut',m.name),messageTools(msg),sourceButton(content)),content)) :
            el('.question',el('.bubble',msg.text),el('.line.message-meta',messageTools(msg)))
          row.dataset.original = String(index)
          row.dataset.speaker = m.key
          details.append(row)
        })
      }
      if (details.open) populate()
      details.addEventListener('toggle',()=>{ if (details.open) populate() })
      details.populate = populate
    }
    const retry = t('刷新原会话','Refresh original conversation')
    const header = el('.bar.context-head',el('.line',icon('history',16),t('原对话','History'),tabs),
      tool('round',retry,()=>{ expanded=true; readOriginal(m,ready); draw(); update() }))
    const foot = people.length>1 ? t('成员分别保留自己的对话上下文。','Each participant keeps its own context.') : ''
    timeline.replaceChildren(details, notice)
    if (foot) timeline.append(el('small.context-note',foot))
    panel.replaceChildren(header,timeline)
    if (scroll) {
      const stream = panel.closest('.stream')
      if (stream && !firstSend) stream.scrollTop = stream.scrollHeight
    }
  }
  panel.reveal = (member,index)=>{
    if (!people.includes(member)) return null
    if (current!==member) {
      selected.set(room,member)
      current = member
      draw()
    }
    const details = timeline.querySelector('details')
    details.open = expanded = true
    details.populate?.()
    return details.querySelectorAll('[data-original]')[index]
  }
  function ready(member) {
    // A rerender can replace this panel while the same request is pending.
    if (!panel.isConnected) return
    // Other agents finishing their previews must not reset the current transcript.
    if (member===current) draw(true)
    else drawTabs()
    update()
  }
  // A native session may have been busy, starting or disconnected when
  // this window opened. Recheck it before ruling out an intended recipient.
  panel.recheck = async m=>{
    if (!people.includes(m) || !blocked(env,m)) return
    const current = records.get(m)
    if (current?.promise) await current.promise
    else {
      readOriginal(m,ready)
      await records.get(m).promise
    }
  }
  for (const m of people) {
    if (!records.has(m)) readOriginal(m,ready)
    else if (records.get(m).promise) records.get(m).promise.then(()=>ready(m))
  }
  draw()
  return panel
}

export function excerptDialog(env, m, rows, create, team) {
  const title = team ? t('检查节选','Review excerpt') : t('带节选新开会话','New chat with excerpt')
  const sample = rows.slice(-6).map(msg=>
    (msg.role==='user'?t('你','You'):m.name)+'\n'+msg.text.slice(0,1800)).join('\n\n')
  const editor = el('textarea',{rows:8,maxLength:20000,value:sample})
  const available = Object.keys(names).filter(key=>key!=='acp' && env.drivers[key]?.installed)
  const use = key=>{
    if (!editor.value.trim()) return
    close()
    return create(key,t('以下是之前的对话节选，供参考。','Previous conversation for reference.') +
      '\n\n' + editor.value.trim() + '\n\n' + t('请接着处理：','Continue with: '))
  }
  const add = t('将节选加入当前会议草稿','Add excerpt to this meeting draft')
  modal(title,el('p', team ? t('可将节选加入本轮草稿，或选择一个 Agent 新开会话。发送前请检查内容。','Add to your current draft or choose an agent for a new chat. Review before sending.') : t('检查要带走的内容，选择一个 Agent 打开草稿。你可以再邀请其他成员，确认后才会发送。',
    'Review the excerpt and choose a new agent. You can invite others before sending the draft.')),
    editor, team ? btn('secondary',add,()=>use(''),icon('layers'),add) : null,
    available.length ? null : el('p.notice',t('未检测到可用的 CLI','No available CLI detected')),
    ...available.map(key=>btn('row',names[key],()=>use(key),avatar(key),el('span.grow',names[key]),icon('arrow'))))
}
