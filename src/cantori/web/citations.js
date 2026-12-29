import { $, btn, el, icon, t, toast, tool, writeClipboard } from './ui.js'
import { originals } from './context.js'
import { rowValues } from './reply.js'

// Native previews are rolling excerpts. Resolve by content and time instead of
// blindly pointing an old quote at the same row number after a refresh.
function fingerprint(message) {
  let h = 0
  for (let i=0;i<message.text.length;i++) h = Math.imul(31,h)+message.text.charCodeAt(i)|0
  return [message.time,message.text.length,h].join('/')
}

export function locate(room,quote) {
  if (!quote.original) return {index:quote.index}
  const member = room.members.find(m=>m.key===quote.key)
  const index = member ? originals(member).findIndex(m=>fingerprint(m)===quote.original) : -1
  return {member,index}
}

export function quotedText(text,quote) {
  if (!quote) return text
  const heading = t('引用 ','Quoted from ')+quote.from
  return heading+'\n'+quote.text.split('\n').map(line=>'> '+line).join('\n')+'\n\n'+text
}

// A quoted table stays Markdown on the wire. Show its values in the draft
// and a small, inert table in the confirmation sheet.
function cells(quote) {
  if (!quote.table) return
  const [head,,...body] = quote.text.split('\n')
  const values = line => line.slice(2,-2).split(' | ').map(cell=>cell.replaceAll('\\|','|'))
  return [values(head),...body.map(values)]
}

export function quotePreview(quote) {
  const rows = cells(quote)
  if (!rows) return el('p.quote-preview',quote.text)
  const [headers,...body] = rows
  const row = (values,tag) => el('tr',values.map(value=>el(tag,value)))
  return el('.quote-preview.content',el('.table-scroll',el('table',
    el('thead',row(headers,'th')),el('tbody',body.map(values=>row(values,'td'))))))
}

export function quoteChip(quote,show,clear) {
  const rows = cells(quote)
  const preview = rows ? (rows.length>1 ? rows.slice(1) : rows).map(row=>row.join(' · ')).join('  /  ') : quote.text
  const open = btn('quote-open',t('定位原文','Go to source'),()=>show(quote),
    icon('quote',15),el('strong.cut',quote.from),el('span.cut',preview.replace(/\s+/g,' ')))
  return el('.quote-chip',open,clear ? tool('close',t('取消引用','Remove quote'),clear) : null)
}

function selectedRows(range,table) {
  const rows = Array.from(table.rows).filter(row=>range.intersectsNode(row))
  if (!rows.length || !table.tHead) return
  const line = row=>'| '+rowValues(row).map(value=>value.replaceAll('|','\\|')).join(' | ')+' |'
  const head = table.tHead.rows[0]
  return [line(head),'|'+ '---|'.repeat(head.cells.length),...rows.filter(r=>r!==head).map(line)].join('\n')
}

function parent(node) {
  return node.nodeType===1 ? node : node.parentElement
}

export function selectionTools(getRoom,stage,review) {
  const bar = el('.selection-tools',{hidden:true})
  document.body.append(bar)
  let pending, selecting=false
  function hide() { bar.hidden = true }
  function update() {
    hide()
    const selection = window.getSelection()
    const room = getRoom()
    if (!room || selecting || !selection?.rangeCount || selection.isCollapsed || $('dialog[open]') || $('.onboarding')) return
    const range = selection.getRangeAt(0)
    const row = parent(range.commonAncestorContainer)?.closest('.stream .answer')
    const content = parent(range.commonAncestorContainer)?.closest('.content,.raw-reply')
    if (!row || !content) return
    const rect = range.getBoundingClientRect()
    if (!rect.height) return
    const region = row.closest('.stream').getBoundingClientRect()
    if (rect.bottom<region.top || rect.top>region.bottom) return
    const text = selection.toString().trim()
    if (!text) return
    const index = Number(row.dataset.index ?? row.dataset.original)
    const member = room.members.find(m=>m.key===row.dataset.speaker)
    const original = member && originals(member)[index]
    const msg = original || room.messages[index]
    if (!msg) return
    const table = parent(range.commonAncestorContainer)?.closest('table')
    const first = parent(range.startContainer)?.closest('td,th')
    const last = parent(range.endContainer)?.closest('td,th')
    const grid = table && first!==last && selectedRows(range,table)
    const excerpt = grid || text
    const quote = {text:excerpt,index,from:member?.name || msg.name,key:member?.key || msg.key}
    if (grid) quote.table = true
    if (original) quote.original = fingerprint(original)
    const use = handler=>{
      if (getRoom()!==room) return
      if (excerpt.length>12000) return toast(t('请选取不超过 12,000 字符的片段','Select up to 12,000 characters'))
      hide()
      selection.removeAllRanges()
      handler(quote)
    }
    const copy = t('复制','Copy')
    const cite = table && first!==last ? t('引用表格行','Quote rows') : t('引用','Quote')
    const ask = t('邀请复核','Ask for review')
    bar.replaceChildren(btn('selection-copy',copy,async()=>{
      await writeClipboard(text)
      hide()
      toast(t('已复制','Copied'))
    },icon('copy',15)))
    if (room.id!=='example') bar.append(
      btn('selection-quote',cite,()=>use(stage),icon('quote',15),cite),
      btn('selection-review',ask,()=>use(review),icon('review',16),ask))
    bar.hidden = false
    bar.style.left = Math.max(8,Math.min(innerWidth-bar.offsetWidth-8,rect.left+rect.width/2-bar.offsetWidth/2))+'px'
    const above = rect.top-bar.offsetHeight-9
    bar.style.top = (above>=region.top ? above : Math.min(rect.bottom+8,region.bottom-bar.offsetHeight-4))+'px'
  }
  bar.onmousedown = e=>e.preventDefault()
  document.addEventListener('pointerdown',e=>{
    if (!bar.contains(e.target)) { selecting=true; hide() }
  })
  const schedule = ()=>{ clearTimeout(pending); pending=setTimeout(update,65) }
  document.addEventListener('pointerup',()=>{selecting=false; schedule()})
  document.addEventListener('pointercancel',()=>{selecting=false; schedule()})
  document.addEventListener('selectionchange',schedule)
  document.addEventListener('scroll',hide,true)
  document.addEventListener('keydown',event=>{ if (event.key==='Escape') hide() })
  window.addEventListener('resize',hide)
}
