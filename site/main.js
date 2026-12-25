const menu = document.querySelector('.download')
document.addEventListener('click', event => {
  if (!menu.contains(event.target)) menu.open = false
})
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.open) {
    menu.open = false
    menu.querySelector('summary').focus()
  }
})
const switcher = document.querySelector('.switcher')
const buttons = switcher.querySelectorAll('button')
for (const button of buttons) {
  button.addEventListener('click', () => {
    for (const tab of buttons) {
      tab.setAttribute('aria-pressed', String(tab === button))
      document.getElementById(tab.getAttribute('aria-controls')).hidden = tab !== button
    }
  })
}
switcher.hidden = false

// Static links keep working without JavaScript and when GitHub rate-limits the API.
async function latest() {
  const version = document.getElementById('version')
  const links = [...menu.querySelectorAll('a')]
  const response = await fetch('https://api.github.com/repos/Victor-Xiaoyu-Ye/Cantori/releases/latest', {
    credentials: 'omit', referrerPolicy: 'no-referrer'
  })
  if (!response.ok) return
  const {tag_name: tag, assets, draft, prerelease} = await response.json()
  if (draft || prerelease || !/^v\d+\.\d+\.\d+$/.test(tag)) return
  const files = new Set(assets.filter(asset => asset.state === 'uploaded').map(asset => asset.name))
  if (!links.every(a => files.has(a.pathname.split('/').pop()))) return
  for (const a of links) a.href = a.href.replace('/latest/download/', '/download/' + tag + '/')
  version.href = version.href.replace('/latest', '/tag/' + tag)
  version.textContent = tag
}
latest().catch(() => {})
