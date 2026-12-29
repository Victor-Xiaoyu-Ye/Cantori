import { btn, el, icon, input, t, toast, tool } from './ui.js'
import { originals } from './context.js'

// Keep the complete text for Find and export. Bound the much more expensive
// rendered tree independently of the number of turns in storage.
const page = 24
const gap = s => s.scrollHeight-s.clientHeight-s.scrollTop
const jumpLabel = t('回到最新消息','Jump to latest')
export const findLabel = t('在会议中查找','Find in meeting')

function findRange(row,term) {
  const walker = document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
  for (let node; (node=walker.nextNode());) {
    if (node.parentElement.closest('[hidden],button,.line')) continue
    const start = node.data.toLowerCase().indexOf(term)
    if (start<0) continue
    const range = new Range()
    range.setStart(node,start)
    range.setEnd(node,Math.min(start+term.length,node.length))
    return range
  }
}

function outline(room,reveal) {
  const nav = el('nav.topic-rail')
  nav.setAttribute('aria-label',t('会议议题','Meeting topics'))
  const prompts = room.messages.flatMap((m,i)=>m.harness ? [] : [i])
  if (prompts.length<4) return nav
  const ticks = el('.topic-ticks')
  const menu = el('.topic-list')
  // The rail stays a few quiet strokes at rest, even after hundreds of turns.
  const stride = Math.max(1,Math.ceil(prompts.length/18))
  const entries = prompts.map((index,i)=>{
    const title = room.messages[index].text.slice(0,180).replace(/\s+/g,' ')
    const row = btn('topic',title,()=>{
      reveal(index)
      nav.classList.add('dismissed')
      row.blur()
    },el('small',String(i+1).padStart(2,'0')),el('span.cut',title))
    if (i%stride===0) ticks.append(el('i'))
    return row
  })
  menu.append(...entries)
  nav.append(ticks,menu)
  nav.onmouseleave = ()=>nav.classList.remove('dismissed')
  nav.onfocusin = ()=>nav.classList.remove('dismissed')
  nav.onmouseenter = ()=>menu.querySelector('.current')?.scrollIntoView({block:'nearest'})
  let active = -1
  nav.track = index=>{
    let next = prompts.findIndex(i=>i>index)
    next = Math.max(0,(next<0 ? prompts.length : next)-1)
    if (active===next) return
    entries[active]?.classList.remove('current')
    entries[next].classList.add('current')
    ticks.children[Math.floor(active/stride)]?.classList.remove('current')
    ticks.children[Math.floor(next/stride)]?.classList.add('current')
    active = next
  }
  return nav
}

export function reading(room,stream,draw,initialIndex) {
  const list = stream.querySelector('.messages')
  const history = stream.querySelector('.original')
  const desk = stream.parentElement
  const rows = room.messages
  let count = rows.length, end = count
  if (initialIndex!=null) end = Math.min(count,initialIndex+page)
  let start = Math.max(0,end-page*2)
  const up = t('加载更早的发言','Load earlier messages')
  const down = t('加载后续发言','Load later messages')
  const before = btn('page-turn',up,()=>shift(-1),icon('up',14),up)
  const after = btn('page-turn',down,()=>shift(1),icon('down',14),down)
  list.before(before)
  list.after(after)
  const latest = btn('jump-latest',jumpLabel,()=>{
    end = rows.length
    start = Math.max(0,end-page*2)
    display()
    follow()
  },icon('down',17))
  const rail = outline(room,index=>reveal({index}))
  const box = el('.find-box',{hidden:true})
  desk.querySelector('.bottom,.demo').append(latest)
  desk.append(rail,box)
  let tracking = false, frame = 0, shifting = false
  let activeHit, flash
  const mounted = new Map()
  function display() {
    for (const [index,node] of mounted) {
      if (index<start || index>=end) {
        node.remove()
        mounted.delete(index)
      }
    }
    const batch = document.createDocumentFragment()
    for (let i=start;i<end;i++) {
      if (mounted.has(i)) {
        if (batch.firstChild) list.insertBefore(batch,mounted.get(i))
        continue
      }
      const node = draw(rows[i])
      node.dataset.index = String(i)
      mounted.set(i,node)
      batch.append(node)
    }
    list.append(batch)
    before.hidden = start===0
    after.hidden = end===rows.length
  }

  function firstVisible() {
    const top = stream.getBoundingClientRect().top + 12
    for (let i=start;i<end;i++) if (mounted.get(i)?.getBoundingClientRect().bottom>top) return i
    return Math.max(0,end-1)
  }
  function shift(direction) {
    if (shifting || (direction<0 ? !start : end===rows.length)) return
    const index = firstVisible()
    const anchor = mounted.get(index)
    if (!anchor) return
    const y = anchor.getBoundingClientRect().top
    if (direction<0) {
      start = Math.max(0,start-page)
      end = Math.min(end,Math.max(index+1,start+3*page))
    } else {
      end = Math.min(rows.length,end+page)
      start = Math.max(start,Math.min(index,end-3*page))
    }
    display()
    if (y<stream.getBoundingClientRect().bottom) stream.scrollTop += anchor.getBoundingClientRect().top-y
    shifting = true
    requestAnimationFrame(()=>{shifting=false})
  }
  function refresh() {
    if (!stream.isConnected) return
    latest.hidden = end===rows.length && gap(stream)<120
    if (rail.track) rail.track(firstVisible())
  }
  function follow() {
    tracking = true
    stream.scrollTop = stream.scrollHeight
    refresh()
  }
  function onScroll() {
    tracking = end===rows.length && gap(stream)<32
    if (frame) return
    frame = requestAnimationFrame(()=>{
      frame = 0
      if (!stream.isConnected) return
      if (start && Math.abs(before.getBoundingClientRect().bottom-stream.getBoundingClientRect().top)<80) shift(-1)
      else if (end<rows.length && gap(stream)<80) shift(1)
      refresh()
    })
  }
  stream.tabIndex = -1
  stream.onscroll = onScroll
  // A late image, diagram or font can change height after the turn ends.
  const observer = new ResizeObserver(()=>{
    if (tracking && end===rows.length) follow()
    else refresh()
  })
  observer.observe(list)

  function update(changes) {
    const stick = tracking && gap(stream)<36
    const current = !stick && firstVisible()
    const anchor = !stick && mounted.get(current)
    const top = anchor && anchor.getBoundingClientRect().top
    if (count!==rows.length) {
      if (end===count) end = rows.length
      count = rows.length
      display()
    }
    for (const msg of changes) {
      const i = rows.lastIndexOf(msg)
      const old = mounted.get(i)
      if (!old) continue
      const node = draw(msg,old)
      if (node!==old) {
        node.dataset.index = String(i)
        old.replaceWith(node)
        mounted.set(i,node)
      }
    }
    if (stick) follow()
    else {
      if (anchor?.isConnected) stream.scrollTop += anchor.getBoundingClientRect().top-top
      refresh()
    }
  }

  function clearHit() {
    clearTimeout(flash)
    activeHit?.classList.remove('reader-hit')
    CSS.highlights?.delete('cantori-match')
  }

  function reveal({member,index},term='') {
    clearHit()
    tracking = false
    let node
    if (member) node = history.reveal?.(member,index)
    else if (rows[index]) {
      if (!mounted.has(index)) {
        start = Math.max(0,index-page)
        end = Math.min(rows.length,index+page)
        display()
      }
      node = mounted.get(index)
    }
    if (!node) return toast(t('原消息已不在当前记录中','Original message no longer available'))
    const match = term && findRange(node,term)
    if (match && CSS.highlights && window.Highlight) CSS.highlights.set('cantori-match',new Highlight(match))
    activeHit = node
    node.classList.add('reader-hit')
    const rect = (match && match.getBoundingClientRect().height) ? match.getBoundingClientRect() : node.getBoundingClientRect()
    stream.scrollTop += rect.top-stream.getBoundingClientRect().top-Math.min(110,stream.clientHeight/4)
    if (match) {
      const cell = match.startContainer.parentElement.closest('td,th')
      if (cell) cell.scrollIntoView({block:'nearest',inline:'nearest'})
    }
    if (!term) flash = setTimeout(clearHit,1500)
    refresh()
  }

  function find() {
    if (!box.hidden) return box.querySelector('input').select()
    const query = input(findLabel)
    query.setAttribute('aria-label',findLabel)
    const result = el('small',{role:'status'})
    const previous = tool('up',t('上一条','Previous match'),()=>move(-1))
    const next = tool('down',t('下一条','Next match'),()=>move(1))
    let hits=[], at=0
    const term = ()=>query.value.trim().toLowerCase()
    function move(by) {
      if (hits.length) {
        at = (at+by+hits.length)%hits.length
        reveal(hits[at],term())
      } else clearHit()
      previous.disabled = next.disabled = !hits.length
      result.textContent = term() ? hits.length ? (at+1)+' / '+hits.length : t('无结果','No results') : ''
    }
    query.oninput = ()=>{
      const needle = term()
      hits = []
      at = 0
      function collect(items,member) {
        items.forEach((m,index)=>{
          if ([m.text,m.quote?.text].some(s=>s?.toLowerCase().includes(needle))) hits.push({member,index})
        })
      }
      if (needle) {
        collect(rows)
        for (const m of room.members) collect(originals(m),m)
      }
      move(0)
    }
    query.onkeydown = event=>{
      if (event.key==='Enter' && !event.isComposing) {event.preventDefault();move(event.shiftKey?-1:1)}
    }
    box.replaceChildren(icon('search',16),query,result,previous,next,tool('close',t('关闭查找','Close find'),closeFind))
    box.hidden = false
    query.focus()
    query.oninput()
  }
  function closeFind() {
    if (box.hidden) return false
    if (box.contains(document.activeElement)) stream.focus({preventScroll:true})
    box.hidden = true
    clearHit()
    return true
  }
  function dispose() {
    observer.disconnect()
    stream.onscroll = null
    cancelAnimationFrame(frame)
    clearHit()
  }
  display()
  follow()
  return {update,find,closeFind,reveal,dispose,firstVisible,refresh}
}
