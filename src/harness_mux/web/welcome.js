import { $, api, avatar, brand, btn, el, icon, input, names, shortPath, t, tool } from './ui.js'
import { field } from './flow.js'

const sources = ['codex', 'claude', 'agy']
const ids = r => r.source + '/' + r.nativeId
const date = ms => ms ? new Date(ms).toLocaleDateString(document.documentElement.lang,
  {year:'numeric',month:'short',day:'numeric'}) : '—'

export function availability(env, record) {
  if (record.resumeAvailable === false && record.reason === 'sidecar')
    return t('需要连接原项目的 Antigravity App 服务','Connect the original Antigravity App project')
  if (record.reason === 'cli' || (!record.backend && !env.drivers[record.source]?.installed))
    return t('未检测到对应 CLI','CLI not detected')
  if (record.missingCwd) return t('原项目目录不可用','Original project folder unavailable')
  if (record.resumeAvailable === false)
    return t('原会话暂不可续聊','Original session unavailable')
  return ''
}

function providerName(row) {
  return names[row.source] + (row.backend === 'app' ? ' App' : row.backend === 'cli' ? ' CLI' : '')
}

export function welcome(env, existing, finish, first = false) {
  const overlay = el('section.onboarding')
  document.body.append(overlay)
  $('main').inert = $('aside').inert = true
  const status = new Map()
  const enabled = new Set()
  const chosen = new Map()
  const linked = new Set(existing.filter(r => r.origin).map(r => ids(r.origin)))
  const skip = first ? t('跳过，直接开始','Skip for now') : t('返回工作区','Back to workspace')
  let locked = false
  const content = el('.stage')
  const lang = t('EN','中文')
  const top = el('.welcome-top.bar', brand(),el('.line',
    btn('lang',lang,()=>{sessionStorage.language = t('en','zh'); location.reload()},lang),
    tool(document.body.classList.contains('dark') ? 'sun' : 'moon',t('切换外观','Toggle appearance'),()=>{
      sessionStorage.theme = document.body.classList.toggle('dark') ? 'dark' : 'light'
      top.querySelector('.tool').replaceChildren(icon(document.body.classList.contains('dark') ? 'sun' : 'moon'))
      const art = overlay.querySelector('.field-art')
      if (art) art.replaceWith(field())
    })))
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
      if (overlay.querySelector('.picker')) intro()
      else exit()
    }
  }

  function intro() {
    message.replaceChildren()
    const cards = el('.sources')
    const nextLabel = t('选择对话','Choose conversations')
    const next = btn('primary.proceed', nextLabel, picker, nextLabel, icon('arrow',17))
    function update() {
      cards.replaceChildren(...sources.map(key => {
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
          cards.children[sources.indexOf(key)].focus({preventScroll:true})
        },el('.bar',avatar(key),el('span.tick',active ? icon('check',14):null)),
        el('strong', names[key]), el('small', count))
        b.setAttribute('aria-pressed',active)
        b.disabled = !result || size === 0
        return b
      }))
      next.disabled = !enabled.size || status.size !== sources.length
    }
    async function scan(key) {
      status.delete(key)
      update()
      try {
        const items = await api('native.list',{source:key})
        status.set(key,{items})
        if (items.length) enabled.add(key)
      } catch (error) { status.set(key,{error:error.message}) }
      update()
    }
    content.replaceChildren(el('.intro', field(),
      el('h1',t('从上次的对话继续','Pick up where you left off')),
      el('p',t('选择历史来源，把不同 Agent 的对话带进同一个工作区。','Choose where to find your conversations and bring them into one workspace.')),
      cards,
      el('.intro-actions', next,btn('subtle',skip,exit,skip)),
      el('.privacy.line',icon('lock',14),t('仅在本机读取 · 保留原始对话 · 不调用模型','Local discovery · Original files preserved · No model calls'))))
    update()
    sources.forEach(key=>{ if (!status.has(key)) scan(key) })
  }

  function picker() {
    const rows = sources.filter(s=>enabled.has(s)).flatMap(s=>status.get(s).items).sort((a,b)=>b.updated-a.updated)
    for(const [k,r] of chosen) if(!enabled.has(r.source)) chosen.delete(k)
    let filter = '', current = rows[0], ticket=0
    const list = el('.pick-list')
    const detail = el('.pick-detail')
    const tabs = el('.pick-tabs')
    const query = input(t('搜索标题或项目目录','Search titles or folders'))
    const count = el('span.selection-count')
    const all = btn('soft',t('全选','Select all'),()=>{
      const remove = visible().every(r=>chosen.has(ids(r)))
      for (const r of visible()) {
        if (remove) chosen.delete(ids(r))
        else chosen.set(ids(r),r)
      }
      refresh()
    })
    const connect = t('导入并编排','Import as team')
    const together = btn('secondary',connect,()=>leave(true,true),icon('layers',17),connect)
    const save = btn('primary',t('导入所选','Import selected'),()=>leave(false,true))
    const panel = el('.picker',el('.pick-heading',
      el('.line',tool('back',t('上一步','Back'),intro),el('h2',t('选择要接入的对话','Choose conversations'))),
      btn('subtle',skip,exit,skip)),
      el('.pick-grid',el('.pick-left',el('.pick-search.line',icon('search',16),query),
        tabs,el('.pick-filter.bar',all,count),list),detail),
      el('.pick-actions',el('small',t('导入会保留原会话。选择 2–8 条可直接组成团队。','Keep each thread. Select 2–8 to work with them as a team.')),
        el('.line',together,save)))
    content.replaceChildren(panel)
    function visible() {
      const q = query.value.trim().toLowerCase()
      return rows.filter(r=>(!filter || r.source === filter) && (r.title+' '+r.cwd+' '+r.nativeId).toLowerCase().includes(q))
    }
    function select(r) {
      if (chosen.has(ids(r))) chosen.delete(ids(r))
      else chosen.set(ids(r),r)
      refresh()
      list.querySelectorAll('.pick-tick')[visible().indexOf(r)]?.focus({preventScroll:true})
    }
    function refresh() {
      const items = visible()
      const n = chosen.size
      const nr = items.length
      all.disabled = !nr
      all.textContent = nr && items.every(r=>chosen.has(ids(r))) ? t('取消全选','Deselect all') : t('全选','Select all')+' ('+nr+')'
      count.textContent = t('已选 ','Selected ')+n
      together.disabled = n<2 || n>8
      save.disabled = n===0
      save.textContent = t('导入所选','Import selected') + (n?' ('+n+')':'')
      tabs.replaceChildren(...['',...sources.filter(s=>enabled.has(s))].map(key => {
        const label = key ? names[key] : t('全部','All')
        return btn('filter'+(filter===key?'.active':''),label,()=>{filter=key; refresh()},label)
      }))
      const previous = current
      if (!items.includes(current)) current = items[0]
      if (previous !== current) preview()
      const scroll = list.scrollTop
      list.replaceChildren(...items.map(r=>{
        const checked = chosen.has(ids(r))
        const check = btn('pick-tick'+(checked?'.checked':''),t('选中 ','Select ')+r.title,()=>select(r),el('span.tick',checked ? icon('check',14) : null))
        check.setAttribute('aria-pressed',checked)
        return el('.pick-item'+(current===r?'.current':''),check,btn('pick-title',r.title,()=>{
          current=r; refresh(); preview()
        },avatar(r.source),el('.grow',el('strong.cut',r.title),el('small.cut',
          (linked.has(ids(r)) ? t('已接入 · ','Linked · ') : '') + (shortPath(r.cwd || '') || providerName(r)))),
          el('small.date',date(r.updated))))
      }))
      list.scrollTop = scroll
      if (!nr) list.append(el('p.muted',t('没有匹配的会话','No matching conversations')))
    }
    async function preview() {
      const target = current
      const currentTicket = ++ticket
      if (!target) {detail.replaceChildren();return}
      const body = el('.sample', el('small',t('读取预览…','Reading preview…')))
      const reason = availability(env,target)
      detail.replaceChildren(el('.sample-heading',
        el('.line',avatar(target.source),providerName(target), el('small',date(target.updated))),
        el('h2',target.title), el('small.cut',{title:target.cwd||''},shortPath(target.cwd||'') || t('原项目','Original project')),
        reason ? el('.notice',reason+' · '+t('可用节选新建对话','Start a new chat with an excerpt')) : null),
        body)
      try {
        const record = await api('native.preview',{source:target.source,nativeId:target.nativeId})
        if (currentTicket !== ticket) return
        body.replaceChildren(...record.messages.slice(-12).map(m=>el('.preview-message',
          el('strong',m.role==='assistant' ? names[target.source] : t('你','You')),el('p',m.text))))
        if (!record.messages.length) body.append(el('small',t('暂无可预览文本','No text available to preview')))
        if (record.truncated || record.messages.length>12) body.prepend(el('small',t('仅显示最近的消息节选','Showing recent excerpts')))
        body.scrollTop = body.scrollHeight
      } catch(e) { body.textContent = e.message }
    }
    query.oninput = refresh
    refresh()
    preview()
    query.focus()
  }
  intro()
}
