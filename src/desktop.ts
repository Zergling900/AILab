// Tauri serves the same compiled UI on WKWebView and WebView2.
export const windows =
  typeof navigator !== 'undefined' &&
  (/^Win/i.test(navigator.platform) || /Windows NT/i.test(navigator.userAgent))
export const shortcut = (key: string) => (windows ? 'Ctrl+' : '⌘') + key
export const fileManager = windows ? '资源管理器' : '访达'
export const basename = (path: string) => path.split(/[\\/]/).pop() ?? path
