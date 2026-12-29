// Math stays inside the Markdown tokenizer so dollar amounts, escaped
// delimiters and verbatim code need no HTML or post-render replacements.
import { el, t, copy, btn, modal, tool } from './ui.js'

const pairs = {'$':'$', '$$':'$$', '\\(':'\\)', '\\[':'\\]'}
const maxMath = 4096

function inlineMath(state,silent) {
  const {src,pos,posMax} = state
  if (src[pos]!=='$' && src[pos]!=='\\') return false
  const open = pairs[src.slice(pos,pos+2)] ? src.slice(pos,pos+2) : src[pos]
  const close = pairs[open]
  const start = pos+open.length
  if (!close || (open==='$' && /[\s$]/.test(src[start]))) return false
  const limit = Math.min(posMax,start+maxMath+close.length)
  for (let i=start;i<limit;i++) {
    if (src[i]==='\n' && open==='$') break
    if (src.startsWith(close,i) && i+close.length<=limit) {
      if (i===start || (open==='$' && (/\s/.test(src[i-1]) || /[\w$]/.test(src[i+1] || '')))) return false
      if (!silent) {
        const token = state.push('math_inline','math',0)
        token.markup = open
        token.content = src.slice(start,i)
      }
      state.pos = i+close.length
      return true
    }
    if (src[i]==='\\') i++
  }
  return false
}

function blockMath(state,start,end,silent) {
  if (state.sCount[start]-state.blkIndent>=4) return false
  const offset = state.bMarks[start]+state.tShift[start]
  const open = state.src.slice(offset,offset+2)
  if (open!=='$$' && open!=='\\[') return false
  const close = pairs[open]
  const lines = []
  for (let i=start;i<end && state.eMarks[i]-offset<=maxMath;i++) {
    if (state.sCount[i]<state.blkIndent && !state.isEmpty(i)) break
    const from = i===start ? offset+2 : state.bMarks[i]+state.tShift[i]
    const line = state.src.slice(from,state.eMarks[i]).trimEnd()
    if (!line.endsWith(close)) {
      lines.push(line)
      continue
    }
    lines.push(line.slice(0,-2))
    const content = lines.join('\n').trim()
    if (!content || content.includes(close)) return false
    if (!silent) {
      const token = state.push('math_block','math',0)
      token.map = [start,i+1]
      token.content = content
      token.markup = open
      state.line = i+1
    }
    return true
  }
  return false
}

export function installMath(md) {
  md.inline.ruler.before('escape','math_inline',inlineMath)
  md.block.ruler.before('fence','math_block',blockMath,{alt:['paragraph','blockquote','list']})
}

export function renderMath(token) {
  const block = token.type==='math_block'
  const open = token.markup || ''
  const text = token.content
  const label = open+text+(pairs[open] || '')
  const node = el(block ? '.math-block' : 'span.math-inline',label)
  if (text.length>maxMath) return node
  import('./math-engine.js').then(({render})=>{
    const output = el('span.math-output')
    // Use native MathML. No font pack, generated HTML strings or network access.
    render(text,output,{
      output:'mathml',displayMode:block || open==='$$' || open==='\\[',
      throwOnError:true,maxExpand:500,maxSize:8,strict:'ignore',
      trust:()=>{throw Error('Unsupported command')}
    })
    // The TeX annotation would duplicate all formulas in copied and searched text.
    output.querySelector('annotation')?.remove()
    node.replaceChildren(output)
    if (block) node.append(copy(text))
    node.dataset.tex = label
  }).catch(()=>{ /* Incomplete or unsupported TeX remains readable as source. */ })
  return node
}

// Serialize layout work in a disposable worker. A bad or very large diagram
// must never stall other replies or prevent a user from copying the source.
let queue = Promise.resolve()
function layout(source) {
  return new Promise(resolve=>{
    const worker = new Worker('./diagram-engine.js',{type:'module'})
    const timeout = setTimeout(()=>finish(null),3000)
    function finish(svg) {
      clearTimeout(timeout)
      worker.terminate()
      resolve(svg)
    }
    worker.onerror = ()=>finish(null)
    worker.onmessage = ({data})=>finish(data)
    worker.postMessage(source)
  })
}

// Rebuild only static SVG shapes. Drop styles, external references, arbitrary
// attributes and IDs. Each diagram gets its own private set of arrow markers.
const svgTags = new Set('svg defs marker g rect line path circle polygon polyline ellipse text tspan'.split(' '))
const geometry = new Set(('viewBox width height x y x1 y1 x2 y2 dx dy rx ry r cx cy points d transform '+
  'stroke-width stroke-dasharray stroke-linecap stroke-linejoin text-anchor font-size font-weight '+
  'orient markerWidth markerHeight refX refY').split(' '))
let serial = 0
function drawing(xml) {
  const ns = 'http://www.w3.org/2000/svg'
  const root = new DOMParser().parseFromString(xml,'image/svg+xml').documentElement
  if (root.localName!=='svg' || !root.querySelector('text')) throw Error()
  const prefix = 'diagram-'+ ++serial+'-'
  function build(input) {
    if (input.namespaceURI!==ns || !svgTags.has(input.localName)) throw Error()
    const node = document.createElementNS(ns,input.localName)
    for (const {name,value} of input.attributes) {
      if (geometry.has(name)) node.setAttribute(name,value)
      if ((name==='fill'||name==='stroke') && /^(?:none|var\(--(?:bg|_[a-z-]+)\))$/.test(value))
        node.setAttribute(name,value)
      if (name==='id' && input.localName==='marker' && /^[\w-]+$/.test(value)) node.id = prefix+value
      if ((name==='marker-start'||name==='marker-end') && /^url\(#[\w-]+\)$/.test(value))
        node.setAttribute(name,value.replace('#','#'+prefix))
    }
    for (const child of input.childNodes) {
      if (child.nodeType===Node.ELEMENT_NODE) node.append(build(child))
      else if (child.nodeType===Node.TEXT_NODE && child.textContent.trim()) node.append(child.textContent)
    }
    return node
  }
  return build(root)
}

const expand = t('放大图表','Expand diagram')
const code = t('显示源码','Show source')
const chart = t('查看图表','Show diagram')
export function diagram(source) {
  const raw = el('pre',{tabIndex:0},source)
  const actions = el('.line',copy(source))
  const panel = el('.snippet.diagram',el('.bar',el('small','Mermaid'),actions),raw)
  if (!source.trim() || source.length>12000 || source.split('\n').length>240) return panel
  queue = queue.then(async()=>{
    if (!panel.isConnected) return
    const xml = await layout(source)
    if (!xml) return
    const show = ()=>{
      const large = drawing(xml)
      const {width,height} = large.viewBox.baseVal
      const zoom = Math.max(1.5,Math.min(3,innerWidth*.84/width,innerHeight*.68/height))
      large.setAttribute('width',width*zoom)
      large.setAttribute('height',height*zoom)
      modal('Mermaid',el('.diagram-view',{tabIndex:0},large))
    }
    const preview = btn('diagram-stage',expand,show,drawing(xml))
    const toggle = tool('code',code,()=>{
      const visual = preview.parentNode===panel
      if (visual) preview.replaceWith(raw)
      else raw.replaceWith(preview)
      toggle.title = visual ? chart : code
      toggle.setAttribute('aria-label',toggle.title)
      toggle.setAttribute('aria-pressed',String(visual))
    })
    actions.prepend(toggle)
    raw.replaceWith(preview)
  }).catch(()=>{ /* Unsupported Mermaid syntax stays a copyable code block. */ })
  return panel
}
