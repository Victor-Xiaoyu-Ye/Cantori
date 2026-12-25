import {el} from './ui.js'

export function field() {
  const view = el('cantori-flow.flow', el('canvas'), el('canvas'))
  view.setAttribute('aria-hidden', 'true')
  return el('.field-art',view,el('img.nucleus',{src:'/mark.svg',alt:''}))
}

// Rasterize the strands once and keep their sampled coordinates. Pulses travel
// along the very same polylines, without evaluating curves at frame time.
function buildScene(base, top, w, h, d) {
  const scale = Math.min(h*.44, w*.25)
  for (const canvas of [base, top]) {
    canvas.width = Math.round(w*d)
    canvas.height = Math.round(h*d)
    canvas.getContext('2d').setTransform(d,0,0,d,canvas.width/2,canvas.height/2)
  }
  const tau = Math.PI * 2
  const colors = ['167,167,172', '202,202,204', '145,145,151', '220,220,222']
  function strand(side, i, t) {
    const phi = i * tau
    const x = side * (0.21 + t * (w / scale / 2 + .24))
    const r = .38 + .38 * Math.sin(t * 5.6 + .7)
    const y = side * (.25 * Math.cos(6*t + .55) - .47 * Math.sin(4.6*t) +
      r * Math.sin(phi + 5*t) + i*.16 + .19*Math.sin(13*t + phi)) * (.65 + .55*t)
    return [x, y]
  }
  function orbit(i, t) {
    const a = t*tau, b = i*tau
    const r = .76 + .115 * Math.sin(3*a + 2*b) + .12*Math.sin(b - a)
    const x = r*Math.cos(a)
    const y = r*Math.sin(a) * (.82 + .18 * Math.sin(2*b + a))
    return [x*Math.cos(b) - y*Math.sin(b), x*Math.sin(b) + y*Math.cos(b)]
  }
  let seed = 97
  const rnd = () => (seed = (seed*16807)%2147483647)/2147483647
  const dark = document.documentElement.classList.contains('dark')
  const ctx = base.getContext('2d')
  ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'
  const color = dark ? colors : ['82,82,86','107,107,113','123,123,128','69,69,72']
  function glow(x,y,r,c,alpha) {
    const grad = ctx.createRadialGradient(x,y,0,x,y,r)
    grad.addColorStop(0,'rgba('+c+','+alpha+')')
    grad.addColorStop(1,'rgba('+c+',0)')
    ctx.fillStyle = grad
    ctx.fillRect(x-r,y-r,2*r,2*r)
  }
  for (const side of [-1,1]) {
    glow(side*scale*.6,-9,scale*1.2,side < 0 ? color[1] : color[2],.095)
  }
  const ink = color.map(c=>'rgb('+c+')')
  for (let i=0; i<w*h/395; i++) {
    const x = (rnd()-.5)*w, y = (rnd()-.5)*h
    const size = .4 + rnd()**4*1.4
    ctx.fillStyle = ink[i%4]
    ctx.globalAlpha = .09+rnd()*.45
    ctx.fillRect(x,y,size,size)
    if (i%57 === 0) { ctx.fillRect(x-3,y,7,.7); ctx.fillRect(x,y-3,.7,7) }
  }
  // Use a separate stream for paths so changes to the background dust count
  // never reshuffle the moving particles on resize.
  seed = 509581777
  const groups = ink.map(ink=>({ink,particles:[]}))
  const points = new Float32Array((192 + 1) * 3)
  function path(fn,index,opacity,n) {
    const group = groups[index]
    ctx.fillStyle = ctx.strokeStyle = group.ink
    ctx.lineWidth = rnd()*.55+.25
    ctx.beginPath()
    for (let j=0;j<=n;j++) {
      const [x,y] = fn(j/n)
      const px = x*scale, py = y*scale
      ctx.lineTo(px,py)
      points[3*j] = px
      points[3*j+1] = py
      const fade = Math.min(1,Math.max(0,(w/2-Math.abs(px))/(.2*w)))
      // Vary the dot area continuously to fade along the path and at the edges.
      points[3*j+2] = Math.sqrt(Math.sin(j/n*Math.PI) * fade)
      if (rnd()<.062) {
        const a = (.016 + rnd()**4*.14)*scale
        const size = rnd()**3*1.35+.25
        ctx.globalAlpha = rnd()*.75
        ctx.fillRect(x*scale+(rnd()-.5)*a, y*scale+(rnd()-.5)*a, size, size)
      }
    }
    ctx.globalAlpha = opacity
    ctx.stroke()
    if (rnd()<.45) {
      const phase=rnd(), speed=.00003+rnd()*.00012
      group.particles.push({points:points.slice(0,3*(n+1)), n, phase, speed,
        radius:.55+speed*4800})
    }
  }
  for (const side of [-1,1]) {
    const inks = side<0 ? [0,1,1] : [0,2,3]
    for (let j=0;j<115;j++) {
      const i = j/115
      path(t=>strand(side,i,t), inks[Math.floor(i*3)],.025+rnd()**3*.19,126)
    }
  }
  ctx.globalAlpha = 1
  const core = ctx.createRadialGradient(0,0,0,0,0,scale*.98)
  const bg = getComputedStyle(document.body).backgroundColor.match(/[0-9]+/g).slice(0,3).join(',')
  core.addColorStop(0,'rgba('+bg+',1)')
  core.addColorStop(.51,'rgba('+bg+',.98)')
  core.addColorStop(1,'rgba('+bg+',0)')
  ctx.globalCompositeOperation='source-over'
  ctx.fillStyle = core
  ctx.fillRect(-scale,-scale,2*scale,2*scale)
  ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'
  for (let j=0;j<115;j++) {
    const i=j/115
    path(t=>orbit(i,t),j%4,.04+rnd()**3*.23,192)
  }
  ctx.globalAlpha = 1
  glow(0,0,.64*scale,color[1],.115)
  // Bake the edge fade into both layers instead of masking the whole animation.
  const fade = ctx.createLinearGradient(-w/2,0,w/2,0)
  fade.addColorStop(0,'transparent')
  fade.addColorStop(.2,'black')
  fade.addColorStop(.8,'black')
  fade.addColorStop(1,'transparent')
  ctx.globalCompositeOperation='destination-in'
  ctx.fillStyle=fade
  ctx.fillRect(-w/2,-h/2,w,h)
  const overlay = top.getContext('2d')
  overlay.globalAlpha = .95
  return {w,h,d,dark,groups,ctx:overlay}
}

// Batch all motes of the same ink into a single fill. Each tick only needs
// linear interpolation and four draws, regardless of the display refresh rate.
function draw({w,h,groups,ctx}, time) {
  ctx.clearRect(-w/2-1,-h/2-1,w+2,h+2)
  for (const group of groups) {
    ctx.fillStyle = group.ink
    ctx.beginPath()
    for (const p of group.particles) {
      const u = (p.phase + time*p.speed)%1 * p.n
      const index = Math.floor(u), i = 3*index, f = u-index
      const a = p.points
      const r = p.radius * (a[i+2] + f*(a[i+5]-a[i+2]))
      if (r < .05) continue
      const x = a[i] + f*(a[i+3]-a[i])
      const y = a[i+1] + f*(a[i+4]-a[i+1])
      ctx.moveTo(x+r,y)
      ctx.arc(x,y,r,0,Math.PI*2)
    }
    ctx.fill()
  }
}

class CantoriFlow extends HTMLElement {
  elapsed = 0
  reduce = matchMedia('(prefers-reduced-motion: reduce)')
  bounds = new ResizeObserver(() => this.resize())
  viewport = new IntersectionObserver(entries => {
    this.visible = entries[entries.length-1].isIntersecting
    this.sync()
  })

  connectedCallback() {
    this.events = new AbortController()
    const options = {signal:this.events.signal}
    document.addEventListener('visibilitychange',this.sync,options)
    this.reduce.addEventListener('change',this.sync,options)
    this.addEventListener('palettechange',this.resize,options)
    this.bounds.observe(this)
    this.viewport.observe(this)
  }

  disconnectedCallback() {
    this.events.abort()
    this.viewport.disconnect()
    this.bounds.disconnect()
    clearTimeout(this.timer)
    this.visible = false
    this.stop()
  }

  resize = () => {
    clearTimeout(this.timer)
    const w=this.clientWidth, h=this.clientHeight
    if (!w || !h || !this.isConnected) return this.stop()
    const d = Math.min(2,devicePixelRatio)
    const old = this.scene
    if (old && old.dark===document.documentElement.classList.contains('dark')) {
      if (old.w===w && old.h===h && old.d===d) return this.sync()
      // Both layers scale together while a window is being dragged. Rebuild
      // at native resolution only after the last resize notification.
      this.timer = setTimeout(this.rebuild, 100)
    } else this.rebuild()
  }

  rebuild = () => {
    const w=this.clientWidth, h=this.clientHeight
    if (!w || !h || !this.isConnected) return
    this.scene = buildScene(this.firstElementChild,this.lastElementChild,w,h,Math.min(2,devicePixelRatio))
    this.sync()
  }

  stop() {
    cancelAnimationFrame(this.frame)
    this.frame = this.last = null
  }

  sync = () => {
    if (!this.scene || !this.visible || document.hidden || this.reduce.matches || !this.isConnected) {
      this.stop()
      return
    }
    if (this.frame == null) this.frame = requestAnimationFrame(this.pulse)
  }

  pulse = time => {
    // Advance in elapsed time, not frame count. Don't catch up a whole
    // background interval or jump across the screen after a long task.
    if (this.last != null) this.elapsed += Math.min(50,Math.max(0,time-this.last))
    this.last = time
    draw(this.scene,this.elapsed)
    this.frame = requestAnimationFrame(this.pulse)
  }
}
customElements.define('cantori-flow',CantoriFlow)
