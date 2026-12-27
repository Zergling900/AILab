import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetModules()
})

describe('desktop host labels', () => {
  it('uses Ctrl and the correct basename on Win32 reported by WebView2', async () => {
    vi.stubGlobal('navigator', { platform: 'Win32', userAgent: '' })
    const { windows, shortcut, basename, fileManager } = await import('../src/desktop')
    expect(windows).toBe(true)
    expect(shortcut('O')).toBe('Ctrl+O')
    expect(fileManager).toBe('资源管理器')
    expect(basename('D:\\项目 1\\课题.md')).toBe('课题.md')
  })

  it('also recognizes the Windows user agent with a hidden platform', async () => {
    vi.stubGlobal('navigator', { platform: '', userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)' })
    expect((await import('../src/desktop')).windows).toBe(true)
  })

  it('keeps Finder and Command shortcuts on Mac', async () => {
    vi.stubGlobal('navigator', { platform: 'MacIntel', userAgent: 'Mozilla/5.0' })
    const { windows, shortcut, basename, fileManager } = await import('../src/desktop')
    expect(windows).toBe(false)
    expect(shortcut('O')).toBe('⌘O')
    expect(fileManager).toBe('访达')
    expect(basename('/工作区/1/ΔE.csv')).toBe('ΔE.csv')
  })
})
