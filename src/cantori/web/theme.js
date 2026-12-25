import {api, btn, el, icon, t} from './ui.js'

const system = matchMedia('(prefers-color-scheme: dark)')
const choices = {
  system: [t('跟随系统','Use system setting'), 'monitor'],
  light: [t('浅色','Light'), 'sun'],
  dark: [t('深色','Dark'), 'moon'],
}
const label = t('外观','Appearance')
const root = document.documentElement

function updateTrigger(button) {
  const [name, symbol] = choices[root.dataset.theme]
  button.title = label + ' · ' + name
  button.setAttribute('aria-label', button.title)
  button.replaceChildren(icon(symbol), icon('down', 12))
}

// Keep the active meeting, draft, scroll position and any open dialog intact.
export function applyTheme(mode) {
  root.dataset.theme = Object.hasOwn(choices, mode) ? mode : 'system'
  const dark = root.dataset.theme === 'system' ? system.matches : root.dataset.theme === 'dark'
  if (root.classList.contains('dark') !== dark) {
    root.classList.toggle('dark', dark)
    for (const view of document.querySelectorAll('.flow')) view.dispatchEvent(new Event('palettechange'))
  }
  document.querySelectorAll('.theme-trigger').forEach(updateTrigger)
}

applyTheme('system')
system.addEventListener('change', () => {
  if (root.dataset.theme === 'system') applyTheme('system')
})

export function themePicker() {
  const trigger = btn('tool.theme-trigger', label, () => setOpen(menu.hidden))
  const menu = el('.theme-menu', {hidden:true})
  const picker = el('.theme-picker', trigger, menu)
  menu.setAttribute('role', 'group')
  menu.setAttribute('aria-label', label)
  trigger.setAttribute('aria-expanded', 'false')
  updateTrigger(trigger)
  function setOpen(open, focus = true) {
    menu.hidden = !open
    trigger.setAttribute('aria-expanded', String(open))
    if (!open) {
      if (focus) trigger.focus()
      return
    }
    const buttons = Object.entries(choices).map(([mode, [name]]) => {
      const active = mode === root.dataset.theme
      const option = btn('theme-option', name, async () => {
        if (menu.inert) return
        menu.inert = true
        try {
          if (!active) applyTheme(await api('workspace.theme', {theme:mode}))
          setOpen(false)
        } finally {
          menu.inert = false
        }
      }, el('span.swatch.' + mode), el('span.grow', name), active && icon('check', 16))
      option.setAttribute('aria-pressed', String(active))
      return option
    })
    menu.replaceChildren(...buttons)
    menu.querySelector('[aria-pressed=true]').focus()
  }
  picker.addEventListener('keydown', e => {
    if (menu.hidden) return
    if (e.key === 'Escape') {
      e.preventDefault()
      setOpen(false)
    } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      e.preventDefault()
      const buttons = [...menu.children]
      const next = buttons.indexOf(document.activeElement) + (e.key === 'ArrowDown' ? 1 : -1)
      buttons[(next + buttons.length) % buttons.length].focus()
    }
  })
  picker.addEventListener('dismiss', () => setOpen(false, false))
  return picker
}

function dismissOutside(event) {
  for (const menu of document.querySelectorAll('.theme-menu:not([hidden])')) {
    if (!menu.parentNode.contains(event.target)) menu.parentNode.dispatchEvent(new Event('dismiss'))
  }
}
document.addEventListener('pointerdown', dismissOutside, true)
document.addEventListener('focusin', dismissOutside, true)
