import {el} from './ui.js'

// Draw a field of light around a rotating bundle of elliptical orbits.
// The detailed filaments are cached. Only the motes move between resizes.
export function field(compact = false) {
  const base = el('canvas')
  const top = el('canvas')
  const view = el('.flow', base, top)
  view.setAttribute('aria-hidden', 'true')
  const reduce = matchMedia('(prefers-reduced-motion: reduce)')
  let frame, w, h, scale, particles, color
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
  function resize() {
    if (!view.isConnected) { observer.disconnect(); return }
    w = view.clientWidth
    h = view.clientHeight
    if (!w || !h) return
    const d = Math.min(2, devicePixelRatio)
    scale = Math.min(h*.44, w*.25)
    for (const canvas of [base,top]) {
      canvas.width = w*d
      canvas.height = h*d
      canvas.getContext('2d').setTransform(d,0,0,d,w*d/2,h*d/2)
    }
    let seed = 97
    const rnd = () => (seed = (seed*16807)%2147483647)/2147483647
    const dark = document.documentElement.classList.contains('dark')
    const ctx = base.getContext('2d')
    ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'
    color = dark ? colors : ['82,82,86','107,107,113','123,123,128','69,69,72']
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
    for (let i=0; i<w*h/395; i++) {
      const x = (rnd()-.5)*w, y = (rnd()-.5)*h
      const size = .4 + rnd()**4*1.4
      ctx.fillStyle = 'rgba('+color[i%4]+','+(.09+rnd()*.45)+')'
      ctx.fillRect(x,y,size,size)
      if (i%57 === 0) { ctx.fillRect(x-3,y,7,.7); ctx.fillRect(x,y-3,.7,7) }
    }
    particles = []
    function path(fn,c,opacity,n) {
      ctx.lineWidth = rnd()*.55+.25
      ctx.strokeStyle = 'rgba('+c+','+opacity+')'
      ctx.beginPath()
      for (let j=0;j<=n;j++) {
        const [x,y] = fn(j/n)
        ctx.lineTo(x*scale,y*scale)
        if (rnd()<.062) {
          const a = (.016 + rnd()**4*.14)*scale
          const size = rnd()**3*1.35+.25
          ctx.fillStyle = 'rgba('+c+','+rnd()*.75+')'
          ctx.fillRect(x*scale+(rnd()-.5)*a, y*scale+(rnd()-.5)*a, size, size)
        }
      }
      ctx.stroke()
      if (rnd()<.45) particles.push({fn,c,t:rnd(),speed:.00003+rnd()*.00012})
    }
    for (const side of [-1,1]) {
      for (let j=0;j<115;j++) {
        const i = j/115
        path(t=>strand(side,i,t), color[(side<0 ? [0,1,1] : [0,2,3])[Math.floor(i*3)]],.025+rnd()**3*.19,126)
      }
    }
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
      path(t=>orbit(i,t),color[j%4],.04+rnd()**3*.23,192)
    }
    glow(0,0,.64*scale,color[1],.115)
    cancelAnimationFrame(frame)
    if (!reduce.matches && !compact) frame = requestAnimationFrame(pulse)
  }
  let last = 0
  function pulse(time) {
    if (!view.isConnected) { observer.disconnect(); return }
    frame = requestAnimationFrame(pulse)
    if (time-last < 40) return
    last=time
    const ctx=top.getContext('2d')
    ctx.clearRect(-w/2,-h/2,w,h)
    for(const p of particles) {
      const t=(p.t+time*p.speed)%1
      const [x,y]=p.fn(t)
      ctx.fillStyle='rgba('+p.c+','+.95*Math.sin(t*Math.PI)+')'
      ctx.beginPath()
      ctx.arc(x*scale,y*scale,.55+p.speed*4800,0,tau)
      ctx.fill()
    }
  }
  const observer = new ResizeObserver(resize)
  observer.observe(view)
  view.addEventListener('palettechange', resize)
  return el('.field-art',view,el('img.nucleus',{src:'/mark.svg',alt:''}))
}
