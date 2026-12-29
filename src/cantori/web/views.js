import { $, el, icon, btn, tool, t, modal, close, primary, copy, label, input, select, avatar,
  api, names, agentName, id, toast, clock, shortPath } from './ui.js'

export const member = harness => ({key:id(), harness, name:names[harness], role:'',
  ...(harness==='agy'?{backend:'cli'}:{})})
const inviteTitle = t('邀请 Agent', 'Invite agent')
const chooseTitle = t('已有会话','Existing sessions')
const save = t('保存','Save')
const done = t('完成','Done')
const empty = t('暂无结果','No results')
const status = s => s?.type || s || '—'

function searchBox(placeholder, render) {
  const query = input(placeholder)
  const list = el('.list')
  function update() {
    const rows = render(query.value.toLowerCase())
    list.replaceChildren(...(rows.length ? rows : [el('p.muted', empty)]))
  }
  query.oninput = update
  update()
  return el('.stack', query, list)
}

export function meetingSearch(rows, open) {
  modal(t('搜索会议','Search meetings'), searchBox(t('输入会议名称','Search by title'), query =>
    rows.filter(r => r.title.toLowerCase().includes(query)).map(r =>
      btn('row', r.title, async () => { close(); await open(r.id) }, icon('chat'), el('span.cut', r.title)))))
}

export function invite(env, room, change, single=false) {
  const list = el('.stack')
  const more = el('details.more-agents')
  function choice(key, agent) {
    const driver = env.drivers[key]
    const name = agent ? agentName(agent) + (Object.hasOwn(names,agent) ? ' · ACP' : '') : names[key]
    const installed = agent ? driver.installedProfiles?.includes(agent) : driver.installed
    const count = room.members.filter(m=>m.harness===key && (!agent || m.agent===agent)).length
    const hint = !installed ? (agent ? t('未检测到','Not detected') : t('未检测到 · 检查安装或配置','Not detected · check setup')) :
      agent ? 'ACP · '+agent : t('原生驱动','Native driver')
    const add = btn('row.driver',name,()=>{
      const m = member(key)
      if (agent) { m.agent=agent; m.name=name }
      let n = 1
      while (room.members.some(item=>item.name===m.name)) m.name=name+' '+(++n)
      room.members.push(m)
      change()
      if (!single) update()
    },avatar(key,agent),el('.grow',el('strong',name),el('small',hint)),
      count ? el('span.tag','× '+count) : null,icon('plus'))
    add.disabled = !installed || room.members.length>=8
    return add
  }
  function update() {
    list.replaceChildren(...Object.keys(names).filter(key=>key!=='acp').map(key=>choice(key)))
    const adapters = [...env.profiles].sort((a,b)=>Number(b.installed)-Number(a.installed))
    more.replaceChildren(el('summary',t('更多 Agent · 可选 ACP','More agents · optional ACP')),
      el('small',t('仅在手动邀请后使用 ACP。续聊取决于工具是否支持恢复。','ACP is opt-in. Continuation depends on the adapter.')),
      el('.adapter-grid',adapters.map(p=>choice('acp',p.name))))
    more.hidden=!adapters.length
  }
  update()
  if (single) return modal(t('邀请新成员复核','Invite a new reviewer'),list,more)
  modal(inviteTitle, el('p.muted', t('同一种 Agent 可以邀请多次。点击成员可分配角色，最多 8 位。',
    'Invite the same agent more than once. Click a participant to assign a role. Up to 8 per room.')),
    list, more, el('.bar', btn('soft', chooseTitle, () => sessions(env, room, change), icon('history'), chooseTitle),
      primary(done, close)))
}

export function editMember(env, room, m, change) {
  const driver = env.drivers[m.harness]
  const caps = driver.capabilities
  const fields = {name:input(names[m.harness], m.name, 48),
    role:el('textarea', {rows:3, maxLength:1600, value:m.role,
      placeholder:t('例如，作为测试工程师，指出边界条件并给出用例。','As a test engineer, identify edge cases and propose tests.')})}
  const controls = [label(t('名称','Name'), fields.name), label(t('角色说明','Role instructions'), fields.role)]
  if (m.session || m.origin) {
    controls.push(el('code', m.harness + ':' + (m.session || m.origin.nativeId)), el('small', m.cwd || ''))
  } else {
    const auto = t('沿用 CLI 配置','CLI default')
    function option(key, title, choices) {
      fields[key] = choices ? select({'':auto, ...choices}, m[key]) : input(auto, m[key])
      controls.push(label(title, fields[key]))
    }
    if (m.harness === 'acp') {
      option('agent', 'ACP profile', Object.fromEntries(driver.installedProfiles.map(name => [name, name])))
    }
    if (m.harness === 'agy') option('backend', 'Backend', {app:'App', cli:'CLI'})
    if (caps.supportsModel) option('model', t('模型','Model'))
    if (caps.supportsMultiProvider) option('provider', t('提供商','Provider'))
    if (caps.supportsEffort) option('effort', t('推理强度','Reasoning effort'))
    if (caps.supportsPermissionMode) option('permission-mode', t('权限模式','Permission mode'),
      {default:'default', plan:'plan', 'accept-edits':'accept-edits', 'workspace-write':'workspace-write', auto:'auto'})
  }
  const index = room.members.indexOf(m)
  if (room.members.length > 1) {
    const order = t('发言顺序','Speaking order')
    const move = select(Object.fromEntries(room.members.map((_, i) => [i, String(i + 1)])), index)
    controls.push(label(order, move))
    fields.order = move
  }
  const remove = t('移出会议','Remove')
  modal(names[m.harness], ...controls, el('.bar',
    room.origin && m.origin?.nativeId === room.origin.nativeId ? el('small', t('原会话','Original thread')) : btn('soft.danger', remove, () => {
      room.members = room.members.filter(item => item !== m)
      close()
      change()
    }, icon('trash'), remove),
    primary(save, () => {
      const name = fields.name.value.trim()
      if (!name || room.members.some(item => item !== m && item.name === name)) {
        fields.name.setCustomValidity(t('请输入不重复的名称','Enter a unique name'))
        fields.name.reportValidity()
        fields.name.oninput = () => fields.name.setCustomValidity('')
        return
      }
      if (fields.order) {
        room.members.splice(index, 1)
        room.members.splice(Number(fields.order.value), 0, m)
        delete fields.order
      }
      for (const [key, control] of Object.entries(fields)) m[key] = control.value.trim()
      close()
      change()
    })))
}

export async function sessions(env, room, change) {
  const loading = el('p', t('读取会话中…','Loading sessions…'))
  modal(chooseTitle, loading)
  let result
  try { result = await api('sessions') } catch (error) { loading.textContent = error.message; return }
  if (!loading.isConnected || !$('dialog').open) return
  const warning = Object.values(result.warnings).join(' · ')
  modal(chooseTitle, el('small', t('最近 100 条本机会话。加入后会沿用原工作目录和上下文。',
    'Last 100 local sessions. Imported agents keep their own working directory and context.')),
    searchBox(t('搜索会话、ID 或 Agent','Find by session, ID or agent'), query => result.sessions
      .filter(r => [r.title, r.name, r.sessionId, r.harness].join(' ').toLowerCase().includes(query))
      .map(r => {
        const title = r.title || r.name || r.sessionId
        return btn('row', title, async () => {
          const data = await api('read', {harness:r.harness, session:r.sessionId})
          const active = ['running','inProgress','starting','queued'].includes(data.status)
          function attach(fork) {
            const m = member(r.harness)
            m.session = r.sessionId
            m.cwd = r.cwd
            m.fork = fork
            m.name = (title || m.name).slice(0, 38)
            if (room.members.some(a => a.name === m.name)) m.name += ' ' + m.key.slice(0, 4)
            room.members.push(m)
            close()
            change()
          }
          const back = t('返回','Back')
          const duplicate = room.members.some(a => a.session === r.sessionId && !a.fork && a.harness === r.harness)
          const full = room.members.length >= 8
          const fork = t('以分支加入','Fork on send')
          modal(title, el('code', r.harness + ':' + r.sessionId), el('small', r.cwd || ''),
            el('.bar', t('最近一轮','Latest turn'), el('span.tag', data.status)),
            el('pre.read', data.text || JSON.stringify(data.error) || '—'),
            active && data.turn ? btn('danger.soft', t('中断','Interrupt'), async () => {
              if (!confirm(t('确定中断这轮任务？','Interrupt this turn?'))) return
              await api('interrupt', {harness:r.harness, session:r.sessionId, turn:data.turn, request:id()})
              await sessions(env, room, change)
            }, icon('stop'), t('中断','Interrupt')) : null,
            el('.bar', btn('soft', back, () => sessions(env, room, change), back),
              !active && !full && env.drivers[r.harness]?.capabilities.supportsFork ?
                btn('soft', fork, () => attach(true), icon('branch'), fork) : null,
              !active && !full && !duplicate ? primary(t('加入会议','Invite'), () => attach(false)) : null))
        }, avatar(r.harness,r.agent), el('.grow', el('strong.cut', title), el('small.cut', r.sessionId)),
        el('small', status(r.status)))
      })), warning ? el('small', warning) : null)
}

export async function commands() {
  const help = await api('commands')
  const title = t('命令参考','CLI reference')
  modal(title, searchBox(t('搜索命令或参数，例如 --node','Search commands or flags, e.g. --node'), query =>
    Object.entries(help).filter(([name, text]) => (name + text).toLowerCase().includes(query))
      .map(([name, text]) => el('details', el('summary', name),
        el('.bar', el('code', name + ' --help'), copy(name + ' --help')), el('pre', text)))))
}

export function bus() {
  const actor = input('host', 'host')
  const scope = input('default','default')
  const kind = select({mail:t('邮件','Mail'), inbox:t('通知','Inbox')})
  const list = el('.list')
  const data = () => ({actor:actor.value, scope:scope.value})
  const compose = t('新消息','Compose')
  const show = t('读取','Load')
  const ack = t('确认收到','Acknowledge')
  const push = t('发送','Send')
  const refresh = async () => {
    const box = kind.value
    const d = data()
    list.replaceChildren()
    const result = await api(box + '.list', d)
    list.replaceChildren(...result.messages.map(m => {
      const mail = box === 'mail'
      const address = {...d, id:mail ? m.id : String(m.seq)}
      const text = el('p', m.preview || m.summary)
      const button = btn('soft', ack, async () => {
        if (!mail && !confirm(t('将确认到这条通知为止的所有消息。','Acknowledge through this notification?'))) return
        await api(box + '.ack', address)
        await refresh()
      }, icon('check', 15), ack)
      const block = el('details',
        el('summary', (m.from || m.sender) + ' · ' + (m.subject || m.kind || m.id) + ' · ' + clock(m.ts*1000)),
        text, (mail ? m.acked : m.seq <= result.cursorSeq) ? el('small', t('已确认','Acknowledged')) : button)
      if (mail) block.ontoggle = async () => {
        if (!block.open) return
        try { text.textContent = (await api('mail.read', address)).message.body }
        catch (e) { text.textContent = e.message }
      }
      return block
    }))
    if (!list.childElementCount) list.append(el('p.muted', empty))
  }
  function display() {
    const box = kind.value
    modal(t('协作消息','Messages'), kind, el('.pair', label(t('身份','Identity'), actor),
      label(box === 'mail' ? t('作用域','Scope') : t('频道','Channel'), scope)),
      el('.bar', btn('soft', compose, () => {
        const mail = box === 'mail'
        const to = input('reviewer')
        const subject = input(mail ? t('主题','Subject') : 'milestone', mail ? '' : 'milestone')
        const body = el('textarea', {rows:5, maxLength:mail ? 65536 : 1024})
        modal(compose, el('small', actor.value + ' · ' + scope.value),
          mail ? label(t('收件人（新地址自动登记）','Recipient (registers new addresses)'), to) : null,
          label(mail ? t('主题','Subject') : t('类型','Kind'), subject), label(t('正文','Message'), body),
          el('.bar', btn('soft', t('返回','Back'), display, t('返回','Back')), primary(push, async event => {
            const send = event.currentTarget
            send.disabled = true
            try {
              await api(mail ? 'mail.send' : 'inbox.push', {...data(), request:id(), to:to.value,
                subject:subject.value, kind:subject.value, body:body.value})
              display()
              toast(t('已发送','Sent'))
            } finally { send.disabled = false }
          })))
      }, icon('plus'), compose), primary(show, refresh)), list)
  }
  kind.onchange = display
  for (const control of [kind, actor, scope]) control.oninput = () => list.replaceChildren()
  display()
}

export function guide() {
  modal(t('快速上手','Quick start'),
    el('h3',t('从旧对话继续','Continue earlier work')),
    el('p',t('从「接入历史」选择 Codex、Claude Code、Antigravity、DSH、Pi、OpenCode 或 Gemini CLI，勾选 2–8 条对话后选择「导入并编排」。选择项目后，点「项目内各选最新」即可为每款可续聊的原生工具选中最近一条记录。要分享原文，请打开节选并检查草稿。Antigravity App 原会话需要项目服务，离线时可带节选新开会话。',
      'Use Import history for Codex, Claude Code, Antigravity, DSH, Pi, OpenCode or Gemini CLI. Pick 2–8 threads and choose Import as team. Latest per agent selects each available native tool’s most recent chat in the project. Review an excerpt before sharing it. Antigravity App needs the original project sidecar to resume. Offline, open a new chat with an excerpt.')),
    el('h3',t('1　选择参会成员','1　Build a panel')),
    el('p',t('先安装并登录要用的 CLI。默认配置下，Cantori 在后台调用原生驱动，无需另开窗口或配置 ACP。点击成员设置角色，也可以邀请同一款 Agent 两次。','Install and sign in to the CLIs you want to use. By default, Cantori runs native drivers in the background without separate windows or ACP setup. Click a name to assign a role or invite the same agent twice.')),
    el('.bar', el('code','cantori harness doctor --format text'), copy('cantori harness doctor --format text')),
    el('h3',t('2　选择讨论方式','2　Choose how to collaborate')),
    el('p',t('并行模式下，每位成员独立回答。圆桌模式按列表顺序发言，后面的成员会收到本轮前面成员的回复节选。点团队图中的成员或输入 @ 可以单独追问。','Parallel asks everyone independently. Roundtable shares excerpts from earlier replies in the same round, in roster order. Use @ for a directed follow-up.')),
    el('h3',t('3　整理结论','3　Capture decisions')),
    el('p',t('点击「总结」会把最近的讨论交给你选择的成员。可导出 Markdown 记录。会议以明文保存在本机 Cantori 状态目录的 web 文件夹中。删除会议不影响 CLI 会话。','Summarize sends recent discussion to a participant you choose. Export as Markdown. Meetings are stored in plain text under web in your local Cantori state directory. Deleting a meeting keeps CLI sessions.')),
    el('small', t('关闭页面会停止后续轮流发言，已接收的任务继续运行。需要授权时请回到原客户端。','Closing this tab stops future roundtable submissions. Accepted tasks continue. Handle approvals in the original client.')))
}
