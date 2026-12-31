// Only known refusals before a turn starts can be restored to a draft.
// A timeout or missing receipt must never trigger another dispatch.
import { api, btn, el, icon, id, label, select, t } from './ui.js'

export function refusal(msg) {
  if (!msg || msg.turn || msg.status!=='unconfirmed') return
  // Old meeting records have no operation field.
  if (msg.operation==='branch' && msg.error?.startsWith('Fork requires a completed turn boundary')) return 'wait'
  if (msg.operation && msg.operation!=='send') return
  if (msg.harness==='codex' && /^thread\/resume: thread [\w.-]+ already has an active writer\.?$/i.test(msg.error))
    return 'writer'
  if (msg.harness==='agy' && /^Missing native agy CLI ID\. Check the previous turn before creating a new session\.?$/i.test(msg.error))
    return 'fresh'
}

const notes = {
  writer:t('未发送。另一个客户端正在使用这条 Codex 会话。','Not sent. Another client is using this Codex thread.'),
  wait:t('未发送。请等原会话完成当前任务，再创建分支。','Not sent. Wait for the current task to finish before branching.'),
  fresh:t('未发送。Antigravity 没有返回可续聊的会话 ID。','Not sent. Antigravity did not return a resumable session ID.')
}

function latest(rows,member) {
  for (let i=rows.length-1;i>=0;i--) if (rows[i].key===member.key) return rows[i]
}

function applies(member,msg) {
  if (!member?.session || member.harness!==msg?.harness || member.fork) return false
  if (refusal(msg)==='writer' && msg.error.split(' ')[2]!==member.session) return false
  return (!msg.attemptedSession || msg.attemptedSession===member.session) &&
    (member.harness!=='agy' || member.backend!=='app')
}

// Restoring a draft must not broaden its audience. A partly delivered round
// is always recovered one participant at a time.
export function recoveryNotice(room,msg,stage) {
  const kind = refusal(msg)
  if (!kind) return
  const rows = room.messages
  const member = room.members.find(m=>m.key===msg.key)
  const notice = el('.problem.recovery',el('span',notes[kind]))
  const detail = t('详情','Details')
  notice.append(el('details',el('summary',detail),el('small',msg.error),
    msg.request ? el('small','request-id  '+msg.request) : null))
  if (!applies(member,msg) || latest(rows,member)!==msg) return notice
  let i = rows.lastIndexOf(msg)
  while (i>=0 && rows[i].harness) i--
  const prompt = rows[i]
  if (!prompt?.text || prompt.summary) return notice
  let end = i+1
  while (end<rows.length && rows[end].harness) end++
  const round = rows.slice(i+1,end)
  const all = room.members.length===round.length && room.members.every(m=>{
    const row = round.find(r=>r.key===m.key)
    return refusal(row) && applies(m,row) && latest(rows,m)===row
  })
  if (all && msg!==round.at(-1)) return notice
  const action = all ? t('恢复到草稿','Restore draft') : t('仅为此成员恢复草稿','Restore draft for this agent')
  notice.append(btn('soft.recover-turn',action,()=>stage(prompt,all ? '' : msg.key),icon('round',15),action))
  return notice
}

export async function recoveryPlans(room,members) {
  const plans = new Map()
  await Promise.all(members.map(async m=>{
    const previous = latest(room.messages,m)
    if (!applies(m,previous)) return
    let kind = refusal(previous)
    // A live runner can also be waiting for its first native ID. Only a
    // completed, locally verified overlay can offer a replacement session.
    if (m.harness==='agy' && (kind==='fresh' ||
        (!m.origin && ['interrupted','failed','cancelled'].includes(previous.status)))) {
      const result = await api('session.check',{session:m.session,harness:'agy'})
      kind = result.recovery
    }
    if (kind==='writer' || kind==='wait') {
      const choice = select({
        fork:t('在新分支继续，保留上下文','Continue in a new branch with history'),
        send:t('重试原会话，需先释放占用','Retry original after the other client releases it')
      },'fork')
      choice.className = 'recovery-choice'
      plans.set(m,{control:label(t('Codex 会话被占用','Codex thread in use'),choice),route:()=>choice.value})
    } else if (kind==='fresh') {
      plans.set(m,{control:el('small.recovery-note',t(
        '将在原目录新建 Antigravity CLI 会话。保留会议记录，不自动传入旧对话。',
        'Start a new Antigravity CLI session in the original folder. The meeting stays here. Previous chats are not sent.')),
        route:()=>'fresh'})
    }
  }))
  return plans
}

// No prompt accompanies the fork. Persist the verified branch before the
// separate send so a downstream error cannot silently fork the parent twice.
export async function branch(member,save) {
  const source = member.session
  const child = await api('branch',{harness:'codex',session:source,request:id()})
  if (!child.sessionId || child.sessionId===source) throw Error(t('无法确认新分支','Could not confirm the new branch'))
  member.continuedFrom = source
  member.session = child.sessionId
  member.provider = child.provider
  await save()
}

// A failed turn has a receipt. Keep the attempt and its diagnostics intact,
// then target the exact same participant with a separately confirmed request.
function locationDenied(msg) {
  return /this feature is not available in your location/i.test(msg.error || '')
}

export function retrySource(room,msg) {
  if (room.id==='example' || msg.status!=='failed' || !msg.turn || !msg.session || !msg.key) return
  const member = room.members.find(m=>m.key===msg.key)
  if (!member || member.fork || member.session!==msg.session || member.harness!==msg.harness ||
      (msg.agent && member.agent!==msg.agent) ||
      (msg.provider && member.provider && msg.provider!==member.provider)) return
  const rows = room.messages
  const index = rows.lastIndexOf(msg)
  if (index<1 || rows.some(r=>!r.harness && r.retryOf===index)) return

  // Keep the original round boundary across successive failures. Never use
  // other participants' later replies or messages from the next question.
  let failed = index
  let mode
  while (failed>0) {
    let start = failed-1
    while (start>=0 && rows[start].harness) start--
    const prompt = rows[start]
    if (!prompt?.text?.trim()) return
    mode ??= prompt.mode || room.mode
    if (prompt.retryOf==null) {
      const context = prompt.summary ? rows.slice(0,start) :
        mode==='round' ? rows.slice(start+1,failed) : []
      return {member,index,prompt,mode,context}
    }
    const prior = prompt.retryOf
    if (!Number.isInteger(prior) || prior<1 || prior>=start ||
        rows[prior].status!=='failed' || rows[prior].key!==msg.key || rows[prior].harness!==msg.harness) return
    failed = prior
  }
}

export function failedNotice(room,msg,retry) {
  const location = locationDenied(msg)
  const error = msg.error || ''
  const label = t('重试','Retry')
  const summary = location ? t('当前地区不可用。','This feature is not available in your location.') :
    error.length>180 ? error.slice(0,177)+'…' : error
  const action = retrySource(room,msg) ? btn('soft.retry-turn',label,async event=>{
    const button = event.currentTarget
    button.disabled = true
    try { await retry(msg) }
    finally { if (button.isConnected) button.disabled = false }
  },icon('round',15),label) : null
  return el('.problem.failure',el('.failure-line',
    el('.grow',el('strong',t('运行失败','Failed')),summary ? ' · '+summary : null),action),
    msg.request || location || summary!==error ?
      el('details',el('summary',t('详情','Details')),location || summary!==error ? el('small',error) : null,
        msg.request ? el('small','request-id  '+msg.request) : null) : null)
}

export function retryWarning(msg) {
  if (locationDenied(msg)) return t('服务商限制了当前地区的使用权限，重试仍可能失败。',
    'The provider restricts access in this location. Retrying may fail again.')
}
