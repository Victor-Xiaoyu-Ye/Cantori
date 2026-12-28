// Shared by the four public pages. Only the last counted date stays in this
// browser. The request contains a page label and a counter type, never a URL.
;(() => {
  const pages = {
    '/Cantori/': 'home', '/Cantori/en/': 'en',
    '/Cantori/guide/': 'guide', '/Cantori/en/guide/': 'manual'
  }
  const page = pages[location.pathname.replace(/index\.html$/, '')]
  if (location.origin !== 'https://victor-xiaoyu-ye.github.io' || !page ||
      window.top !== window || navigator.globalPrivacyControl || navigator.doNotTrack === '1') return

  const key = 'cantori.site.visitDay'
  const endpoint = 'https://cantori-visit-counter.xiaoyuy3.chatgpt.site/api/visit'
  async function count() {
    const day = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)
    let previous
    let kind = 'view'
    try {
      previous = localStorage.getItem(key)
      if (previous !== day) {
        localStorage.setItem(key, day)
        kind = previous ? 'daily' : 'first'
      }
    } catch { /* Without storage, count a page view only. */ }

    try {
      const result = await fetch(endpoint, {
        method: 'POST', credentials: 'omit', referrerPolicy: 'no-referrer',
        mode: 'cors', keepalive: true, cache: 'no-store', redirect: 'error',
        body: page + '.' + kind
      })
      if (result.ok) return
    } catch { /* The site keeps working offline or with a content blocker. */ }
    try {
      if (kind !== 'view' && localStorage.getItem(key) === day) {
        if (previous) localStorage.setItem(key, previous)
        else localStorage.removeItem(key)
      }
    } catch { /* Storage may be disabled during the request. */ }
  }

  function visible() {
    if (document.visibilityState !== 'visible') return
    document.removeEventListener('visibilitychange', visible)
    if (navigator.locks) navigator.locks.request(key, count).catch(() => {})
    else count()
  }
  document.addEventListener('visibilitychange', visible)
  visible()
})()
