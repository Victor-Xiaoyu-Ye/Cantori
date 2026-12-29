import { $, api, avatar, brand, btn, el, icon, input, messageTools, names, agentName, shortPath, t, tool } from './ui.js'
import { field } from './flow.js'
import { reply } from './reply.js'
import { updateButton } from './updates.js'
import { themePicker } from './theme.js'

export const projectKey = (env, path) => {
  if (!path) return ''
  return env.windows ? path.replaceAll('\\','/').toLowerCase() : path
}
export const inProject = (env,r)=>!r.cwdFallback && projectKey(env,r.cwd)===projectKey(env,env.cwd)
export const sourceLabel = row => row.source==='acp' ? agentName(row.agent) + ' · ACP' : names[row.source]

const ids = r => r.source + '/' + r.nativeId

export function availability(env, record) {
  if (record.reason==='legacy') return t('旧版 OpenCode 记录只供预览','Legacy OpenCode history is preview only')
  if (record.reason==='preset') return t('原会话使用自定义 DSH 预设','Custom DSH preset')
  if (record.reason==='profile') return t('当前配置与原会话不匹配','Original profile unavailable')
  if (record.reason==='project') return t('原项目无法确定','Could not identify the original project')
  if (record.reason==='busy') return t('原会话正在运行','Original session busy')
  if (record.reason==='singleTurn') return t('此工具没有提供恢复能力','This adapter does not offer resume')
  if (record.resumeAvailable === false && record.reason === 'sidecar')
    return t('需要连接原项目的 Antigravity App 服务','Connect the original Antigravity App project')
  if (record.reason === 'cli' || (!record.backend && !env.drivers[record.source]?.installed))
    return t('未检测到对应 CLI','CLI not detected')
  if (record.needsProject && !record.cwd) return t('需要确认原项目目录','Locate the original project folder')
  if (record.missingCwd) return t('原项目目录不可用','Original project folder unavailable')
  if (record.resumeAvailable === false)
    return t('原会话暂不可续聊','Original session unavailable')
  return ''
}

function providerName(row) {
  return sourceLabel(row) + (row.backend === 'app' ? ' App' : row.backend === 'cli' && row.source==='agy' ? ' CLI' : '')
}

export function welcome(env, existing, finish, first = false) {
  const sources = Object.keys(env.sources)
  const native = sources.filter(s=>s!=='acp')
  const overlay = el('section.onboarding')
  document.body.append(overlay)
  $('main').inert = $('aside').inert = true
  const status = new Map()
  const enabled = new Set()
  const chosen = new Map()
  const linked = new Set(existing.filter(r => r.origin).map(r => ids(r.origin)))
  const skip = first ? t('跳过，直接开始','Skip for now') : t('返回工作区','Back to workspace')
  let locked = false, auto = false
  const content = el('.stage')
  const lang = t('EN','中文')
  const top = el('.welcome-top.bar', brand(),el('.line',updateButton(env,'soft'),
    btn('lang',lang,()=>{sessionStorage.language = t('en','zh'); location.reload()},lang),
    themePicker()))
  const message = el('.warning',{role:'alert'})
  overlay.append(top,content,message)

  async function leave(together, doImport) {
    if (locked) return
    locked = true
    message.replaceChildren()
    overlay.inert = true
    overlay.classList.add('loading')
    try {
      let rooms = []
      if (doImport) {
        const selections = Array.from(chosen.values(),({source,nativeId})=>({source,nativeId}))
        rooms = await api('native.link',{selections})
        if (auto) {
          const chosenSources = selections.map(r=>r.source).filter(s=>s!=='acp')
          env.followed = await api('workspace.follow',{sources:[...new Set([...env.followed,...chosenSources])]})
        }
      } else if (first) await api('welcome.done')
      await finish(rooms,together)
      $('main').inert = $('aside').inert = false
      overlay.remove()
    } catch (e) {
      message.textContent = e.message
    } finally {
      locked = false
      overlay.inert = false
      overlay.classList.remove('loading')
    }
  }
  const exit = () => leave(false,false)
  overlay.onkeydown = e => {
    if (e.key === 'Escape') {
      if (overlay.querySelector('.picker,.origins')) intro()
      else exit()
    }
  }

  function manage() {
    const following = new Set(env.followed)
    const checks = el('.source-list')
    const profiles = el('.profile-list',env.profiles.map(p=>el('.line.profile'+(p.installed?'.detected':''),
      avatar('acp',p.name),agentName(p.name),p.installed?icon('check',13):null)))
    function toggler(key) {
      const box = el('input',{type:'checkbox',checked:following.has(key)})
      box.onchange=()=>box.checked ? following.add(key) : following.delete(key)
      const info = status.get(key)
      const detected = env.drivers[key]?.installed ? t('已检测 CLI','CLI found') : t('未检测到 CLI','CLI not detected')
      return el('label.locator',avatar(key),el('.grow',el('.line',el('strong',names[key]),
        el('small',detected+' · '+(info?.error || (info?.items?.length??0)+t(' 条对话',' chats')))),
        env.sources[key].map(path=>el('code.cut',{title:path},path))),box)
    }
    checks.replaceChildren(...native.map(toggler))
    const extra = t('包含已有的 Cantori ACP 会话','Include existing Cantori ACP sessions')
    const use = el('input',{type:'checkbox',checked:enabled.has('acp'),disabled:!status.get('acp')?.items?.length})
    const save = t('应用','Apply')
    const more = t('历史来源与自动发现','Sources and discovery')
    content.replaceChildren(el('.origins',
      el('.line',tool('back',t('上一步','Back'),intro),el('h2',more)),
      el('p.muted',t('勾选要持续关注的工具。进入工作区或切回窗口时，侧栏会显示当前项目中尚未接入的对话。点击后才会保存引用。',
        'Select tools to watch. On launch or when you return, the sidebar shows unlinked chats in this project. Only opened chats are linked.')),
      checks,
      el('small',t('找不到对话？请核对上面的目录和启动终端里的环境变量。只有可读的本地记录才能预览。','Missing a chat? Check these paths and your terminal environment. Previews require local history files.')),
      el('h3',t('更多 Agent · 可选 ACP','More agents · optional ACP')), profiles,
      el('small',t('仅列出已由 Cantori 管理的 ACP 会话。可在「邀请 Agent」中显式添加其他工具。','Only ACP threads already managed by Cantori appear here. Invite more tools explicitly from Invite agent.')),
      el('label.line.follow',use,extra+' ('+(status.get('acp')?.items?.length || 0)+')'),
      el('.bar',el('small',t('不会自动向任何工具发消息','Nothing is sent automatically')),
        btn('primary',save,async()=>{
          env.followed=await api('workspace.follow',{sources:[...following]})
          if (use.checked) enabled.add('acp')
          else enabled.delete('acp')
          intro()
        },save))))
  }

  function intro() {
    message.replaceChildren()
    const cards = el('.sources')
    const optionsTitle=t('更多 Agent 与历史来源','More agents and sources')
    const options = btn('soft.options',optionsTitle,manage,icon('sliders',15),optionsTitle)
    const retryLabel=t('重新扫描','Rescan')
    const retry = tool('round',retryLabel,async()=>{
      const result = await api('init')
      Object.assign(env,result)
      chosen.clear()
      enabled.clear()
      status.clear()
      intro()
    })
    const other = el('small.extra-selected')
    const description = el('p')
    const nextLabel = t('选择对话','Choose conversations')
    const skipButton = btn('subtle',skip,exit,skip)
    const next = btn('primary.proceed', nextLabel, picker, nextLabel, icon('arrow',17))
    function update() {
      cards.replaceChildren(...native.map(key => {
        const result = status.get(key)
        const size = result?.items?.length
        const active = enabled.has(key)
        const count = result?.error ? t('读取失败 · 重试','Scan failed · retry') :
          !result ? t('查找本地记录…','Scanning…') : !size ? t('未发现对话','No history found') :
          size + t(' 条本地对话', size===1 ? ' local chat' : ' local chats')
        const b = btn('source.' + key + (active?'.checked':''),names[key], () => {
          if (result?.error) return scan(key)
          if (active) enabled.delete(key)
          else enabled.add(key)
          update()
          cards.children[native.indexOf(key)].focus({preventScroll:true})
        },el('.bar',avatar(key),el('span.tick',active ? icon('check',14):null)),
        el('strong', names[key]), el('small', count))
        b.setAttribute('aria-pressed',active)
        b.disabled = !result || size === 0
        return b
      }))
      const waiting = status.size !== sources.length
      options.disabled = retry.disabled = waiting
      next.disabled = !enabled.size || waiting
      other.textContent = enabled.has('acp')?t('已包含 Cantori ACP 会话','Including Cantori ACP sessions'):''
      next.hidden = !waiting && !sources.some(k=>status.get(k)?.items?.length)
      skipButton.className=next.hidden?'primary':'subtle'
      description.textContent = next.hidden ?
        t('还没有找到历史对话。可以检查扫描目录，或直接开始第一次会议。','No local history yet. Check your source folders or start a new meeting.') :
        t('选择历史来源，把不同 Agent 的对话带进同一个工作区。','Choose where to find your conversations and bring them into one workspace.')
    }
    async function scan(key) {
      status.delete(key)
      update()
      try {
        const items = await api('native.list',{source:key})
        status.set(key,{items})
        if (items.length && key!=='acp') enabled.add(key)
      } catch (error) { status.set(key,{error:error.message}) }
      update()
    }
    content.replaceChildren(el('.intro', field(),
      el('h1',t('从上次的对话继续','Pick up where you left off')),
      description,
      cards, el('.source-tools.line',options,retry,other),
      el('.intro-actions', next,skipButton),
      el('.privacy.line',icon('lock',14),t('仅在本机读取 · 保留原始对话 · 不调用模型','Local discovery · Original files preserved · No model calls'))))
    update()
    sources.forEach(key=>{ if (!status.has(key)) scan(key) })
  }

  function picker() {
    const rows = sources.filter(s=>enabled.has(s)).flatMap(s=>status.get(s).items).sort((a,b)=>b.updated-a.updated)
    for(const [k,r] of chosen) if(!enabled.has(r.source)) chosen.delete(k)
    let filter = '', current, ticket=0
    let items = [], options = [], shown = new Map()
    const list = el('.pick-list')
    const detail = el('.pick-detail')
    const tabs = el('.pick-tabs')
    const filters = ['',...sources.filter(s=>enabled.has(s))]
    for (const key of filters) {
      const label = key ? names[key] : t('全部','All')
      tabs.append(btn('filter',label,()=>{filter=key; refresh()},label))
    }
    const query = input(t('搜索标题或项目目录','Search titles or folders'))
    const count = el('span.selection-count')
    const projects = new Map()
    const folderCounts = new Map()
    const dateFormat = new Intl.DateTimeFormat(document.documentElement.lang,
      {year:'numeric',month:'short',day:'numeric'})
    const dates = new Map()
    for (const row of rows) {
      const date = new Date(row.updated)
      dates.set(row,row.updated && !Number.isNaN(date.getTime()) ? dateFormat.format(date) : '—')
      if (!row.cwd || row.cwdFallback) continue
      const key = projectKey(env,row.cwd)
      if (projects.has(key)) continue
      projects.set(key,row.cwd)
      const name = shortPath(row.cwd)
      folderCounts.set(name,(folderCounts.get(name) || 0)+1)
    }
    const here = projectKey(env,env.cwd)
    const folders = [...projects].sort(([a],[b])=>Number(b===here)-Number(a===here))
    const project = el('select.project-select',el('option',{value:''},t('所有项目','All projects')),
      folders.map(([key,path])=>{
        const name = shortPath(path)
        const display = folderCounts.get(name)>1 ? path : name
        return el('option',{value:key,title:path},(key===here?t('当前项目 · ','Current · '):'')+display)
      }))
    project.setAttribute('aria-label',t('筛选项目','Filter projects'))
    project.onchange = ()=>{project.title=projects.get(project.value)||''; filter=''; query.value=''; refresh()}
    const suggestTitle=t('项目内各选最新','Latest per agent')
    const candidates = items=>{
      const latest = new Map()
      for (const r of items) {
        if (r.source==='acp' || availability(env,r)) continue
        if (!project.value && !inProject(env,r)) continue
        if (!latest.has(r.source)) latest.set(r.source,r)
      }
      return [...latest.values()]
    }
    const suggest = btn('soft.suggest',suggestTitle,()=>{
      chosen.clear()
      for (const r of options) chosen.set(ids(r),r)
      updateSelection()
      show(options[0])
    },icon('spark',14),suggestTitle)
    const follow = el('input',{type:'checkbox',checked:auto})
    follow.onchange=()=>auto=follow.checked
    const discovery = el('label.line.follow',follow,t('以后自动发现所选工具的本项目对话','Discover new project chats from selected native tools'))

    const all = btn('soft',t('全选','Select all'),()=>{
      const remove = items.every(r=>chosen.has(ids(r)))
      for (const r of items) {
        if (remove) chosen.delete(ids(r))
        else chosen.set(ids(r),r)
      }
      updateSelection()
    })
    const connect = t('导入并编排','Import as team')
    const together = btn('secondary',connect,()=>leave(true,true),icon('layers',17),connect)
    const save = btn('primary',t('导入所选','Import selected'),()=>leave(false,true))
    const panel = el('.picker',el('.pick-heading',
      el('.line',tool('back',t('上一步','Back'),intro),el('h2',t('选择要接入的对话','Choose conversations'))),
      btn('subtle',skip,exit,skip)),
      el('.pick-grid',el('.pick-left',el('.pick-search.line',icon('search',16),query),
        el('.pick-project.line',icon('folder',16),project),tabs,el('.pick-filter.bar',all,suggest,count),list),detail),
      el('.pick-actions',el('.pick-help',discovery,el('small',t('选择 2–8 条对话即可组成团队，每位成员保留自己的上下文。','Select 2–8 chats to form a team. Each keeps its own context.'))),
        el('.line',together,save)))
    content.replaceChildren(panel)
    function updateSelection(changed) {
      if (changed) shown.get(changed).sync()
      else for (const item of shown.values()) item.sync()
      const n = chosen.size
      const nr = items.length
      suggest.disabled = options.length===chosen.size && options.every(r=>chosen.has(ids(r)))
      discovery.hidden = ![...chosen.values()].some(r=>r.source!=='acp' && !env.followed.includes(r.source))
      all.disabled = !nr
      all.textContent = nr && items.every(r=>chosen.has(ids(r))) ? t('取消全选','Deselect all') : t('全选','Select all')+' ('+nr+')'
      count.textContent = t('已选 ','Selected ')+n
      together.disabled = n<2 || n>8
      save.disabled = n===0
      save.textContent = t('导入所选','Import selected') + (n?' ('+n+')':'')
    }
    function show(r) {
      shown.get(current)?.node.classList.remove('current')
      current = r
      shown.get(current)?.node.classList.add('current')
      preview()
    }
    function makeRow(r) {
      const key = ids(r)
      const tick = el('span.tick')
      const check = btn('pick-tick',t('选中 ','Select ')+r.title,()=>{
        if (chosen.has(key)) chosen.delete(key)
        else chosen.set(key,r)
        updateSelection(r)
        check.focus({preventScroll:true})
      },tick)
      let selected
      function sync() {
        const checked = chosen.has(key)
        if (selected===checked) return
        selected = checked
        check.classList.toggle('checked',checked)
        check.setAttribute('aria-pressed',checked)
        if (checked) tick.append(icon('check',14))
        else tick.replaceChildren()
      }
      const node = el('.pick-item',check,btn('pick-title',r.title,()=>show(r),
        avatar(r.source,r.agent),el('.grow',el('strong.cut',r.title),el('small.cut',
          (linked.has(key) ? t('已接入 · ','Linked · ') : '') + (r.agent ? agentName(r.agent)+' · ' : '') + (r.projectName || (!r.cwdFallback && shortPath(r.cwd || '')) || providerName(r)))),
        el('small.date',dates.get(r))))
      return {node,sync}
    }
    function refresh() {
      const scroll = list.scrollTop
      const q = query.value.trim().toLowerCase()
      items = rows.filter(r=>(!project.value || (!r.cwdFallback && projectKey(env,r.cwd)===project.value)) &&
        (!filter || r.source === filter) && (!q || (r.title+' '+r.cwd+' '+r.nativeId).toLowerCase().includes(q)))
      options = candidates(items)
      suggest.hidden = options.length===0
      suggest.title = (project.value ? projects.get(project.value) : env.cwd) + ' · '+options.length
      filters.forEach((key,i)=>tabs.children[i].classList.toggle('active',filter===key))
      // Retain only matching rows. Selection and preview changes leave the list in place.
      shown = new Map(items.map(r=>[r,shown.get(r) || makeRow(r)]))
      updateSelection()
      list.replaceChildren(...items.map(r=>shown.get(r).node))
      if (!items.length) list.append(el('p.muted',t('没有匹配的会话','No matching conversations')))
      if (!shown.has(current)) show(items[0])
      list.scrollTop = scroll
    }
    async function preview() {
      const target = current
      const currentTicket = ++ticket
      if (!target) {detail.replaceChildren();return}
      const body = el('.sample', el('small',t('读取预览…','Reading preview…')))
      const reason = availability(env,target)
      detail.replaceChildren(el('.sample-heading',
        el('.line',avatar(target.source,target.agent),providerName(target), el('small',dates.get(target))),
        el('h2',target.title), el('small.cut',{title:target.cwd||''},target.projectName || (target.cwdFallback?t('使用启动目录','Using launch directory'):shortPath(target.cwd||'')) || t('原项目','Original project')),
        reason ? el('.notice',reason+' · '+(target.needsProject ? t('导入后可验证目录','Verify it after importing') :
          t('可用节选新建对话','Start a new chat with an excerpt'))) : null),
        body)
      try {
        const record = await api('native.preview',{source:target.source,nativeId:target.nativeId})
        if (currentTicket !== ticket) return
        body.replaceChildren(...record.messages.slice(-12).map(m=>el('.preview-message',
          el('.line.message-meta',el('strong.cut',m.role==='assistant' ? sourceLabel(target) : t('你','You')),messageTools(m)),
          m.role==='assistant' ? reply(m.text,{origin:{source:target.source,nativeId:target.nativeId},cwd:target.cwd}) : el('p',m.text))))
        if (!record.messages.length) body.append(el('small',t('暂无可预览文本','No text available to preview')))
        if (record.truncated || record.messages.length>12) body.prepend(el('small',t('仅显示最近的消息节选','Showing recent excerpts')))
        body.scrollTop = body.scrollHeight
      } catch(e) { body.textContent = e.message }
    }
    query.oninput = refresh
    refresh()
    query.focus()
  }
  intro()
}
