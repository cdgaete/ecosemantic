(function () {
  var saved
  try {
    var raw = localStorage.getItem('ecosemantic-page')
    if (raw === null) return
    saved = JSON.parse(raw)
  } catch {
    return
  }
  if (saved === null || typeof saved !== 'object' || saved.state === null || typeof saved.state !== 'object') return
  var theme = saved.state.theme
  if (theme === 'dark') document.documentElement.setAttribute('data-theme', 'dark')
  else if (theme === 'system') document.documentElement.setAttribute('data-theme', window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
})()

