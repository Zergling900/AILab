// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, vi, expect } from 'vitest'
import { useState } from 'react'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { invoke } from '@tauri-apps/api/core'
import { open } from '@tauri-apps/plugin-dialog'
import { Lab, type Context } from '../src/api'
import ThemeStudio from '../src/ThemeStudio'
import Drawer from '../src/Drawer'
import Special from '../src/Special'
import {
  AppearanceHost,
  original,
  current,
  contrast,
  empty,
  pigments,
  presets,
  terminalStyle,
  type Library,
  type Palette,
} from '../src/appearance'
import reed from '../themes/examples/reed.adatom-theme.json'
import amber from '../themes/examples/amber.adatom-theme.json'

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }))
vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }))

const terminal = vi.hoisted(() => ({
  create: vi.fn(),
  dispose: vi.fn(),
  options: {} as Record<string, any>,
}))
vi.mock('@tauri-apps/api/event', () => ({ listen: async () => () => {} }))
vi.mock('@xterm/addon-fit', () => ({
  FitAddon: class {
    fit() {}
  },
}))
vi.mock('@xterm/xterm', () => ({
  Terminal: class {
    cols = 80
    rows = 20
    options = terminal.options
    constructor(input: object) {
      terminal.create()
      Object.assign(this.options, input)
    }
    loadAddon() {}
    open() {}
    focus() {}
    write() {}
    onData() {}
    dispose() {
      terminal.dispose()
    }
  },
}))

const green = reed as Palette
const gold = amber as Palette
const initial: Library = { ...empty, revision: 'r1', invalid: 0 }
const html = document.documentElement
const css = (name: string) => html.style.getPropertyValue('--' + name)
const btn = (name: string) => screen.getByRole('button', { name })
const press = (name: string) => fireEvent.click(btn(name))
const slider = (name: string, value: number) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } })
const edit = (text: string) =>
  fireEvent.change(screen.getByLabelText('主题 JSON', { selector: 'textarea' }), {
    target: { value: text },
  })

const media = new EventTarget() as EventTarget & { matches: boolean }
function dark(matches: boolean) {
  act(() => {
    media.matches = matches
    media.dispatchEvent(new Event('change'))
  })
}
beforeEach(() => {
  vi.resetAllMocks()
  media.matches = false
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => media),
  )
  Object.assign(HTMLDialogElement.prototype, {
    showModal(this: HTMLDialogElement) {
      this.setAttribute('open', '')
    },
    close(this: HTMLDialogElement) {
      this.removeAttribute('open')
    },
  })
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  html.removeAttribute('style')
  delete html.dataset.palette
  delete html.dataset.appearance
})

async function start(library = initial, incoming?: Palette) {
  vi.mocked(invoke).mockResolvedValue(library)
  const toast = vi.fn()
  const call = vi.fn(async (method: string, p: any): Promise<any> => {
    if (method === 'theme.save') return { ...p.draft, revision: 'r2', invalid: 0 }
    if (method === 'theme.preview') return p.path ? gold : JSON.parse(p.text)
    if (method === 'theme.export') return 'ok.adatom-theme.json'
    throw new Error('Unexpected call')
  })
  function Desk() {
    const [visible, set] = useState(true)
    const ctx = { call, toast, modal: () => set(false) } as unknown as Context
    return (
      <Lab.Provider value={ctx}>
        {visible ? <ThemeStudio incoming={incoming} /> : <button onClick={() => set(true)}>重开</button>}
      </Lab.Provider>
    )
  }
  render(
    <AppearanceHost>
      <Desk />
    </AppearanceHost>,
  )
  await screen.findByRole('button', { name: '跟随系统' })
  expect(invoke).toHaveBeenCalledWith('rpc', { method: 'theme.catalog', params: {} })
  return { toast, call }
}

describe('theme adapter', () => {
  it('routes a theme from Extensions to the studio without treating it like a workflow', async () => {
    const modal = vi.fn(),
      change = vi.fn(),
      fail = vi.fn()
    const call = vi
      .fn()
      .mockResolvedValueOnce(green)
      .mockResolvedValueOnce({ id: 'agenda', name: '通知', version: '1', entries: [] })
    const ctx = { b: { plugins: [] }, open: vi.fn(), call, modal, change, fail } as unknown as Context
    render(
      <Lab.Provider value={ctx}>
        <Drawer type="plugins" version={1} dirty={vi.fn()} />
      </Lab.Provider>,
    )
    vi.mocked(open).mockResolvedValueOnce('/in/reed.json').mockResolvedValueOnce('/in/agenda.json')
    press('安装本地扩展')
    await waitFor(() => expect(modal).toHaveBeenCalledWith({ type: 'theme', incoming: green }))
    expect(call).toHaveBeenCalledWith('plugin.preview', { path: '/in/reed.json' })
    press('安装本地扩展')
    await waitFor(() =>
      expect(modal).toHaveBeenLastCalledWith(expect.objectContaining({ type: 'confirm' })),
    )
    expect(change).not.toHaveBeenCalled()
    expect(fail).not.toHaveBeenCalled()
  })
  it('shows failed initial catalog and retries instead of saving blank preferences', async () => {
    vi.mocked(invoke)
      .mockRejectedValueOnce(Error('离线读取失败'))
      .mockResolvedValueOnce({ ...initial, current: 'paper' })
    const call = vi.fn()
    const ctx = { call, modal: vi.fn() } as unknown as Context
    render(
      <Lab.Provider value={ctx}>
        <AppearanceHost>
          <ThemeStudio />
        </AppearanceHost>
      </Lab.Provider>,
    )
    await screen.findByText('重新载入')
    expect(btn('应用主题').hasAttribute('disabled')).toBe(true)
    press('重新载入')
    await waitFor(() => expect(html.dataset.palette).toBe(presets.paper.id))
    expect(btn('应用主题').hasAttribute('disabled')).toBe(false)
    expect(call).not.toHaveBeenCalled()
  })
  it('preserves readable status, terminal and plain text on every stock background', () => {
    expect(Object.values(presets).map((t) => t.name)).toEqual(['群青', '赤陶', '夜航', '紫砚'])
    // Deliberately saturated but valid endpoints. Naive interpolation falls to 3.25.
    const saturated = {
      ...green,
      colors: {
        surface: '#ff0000',
        quiet: '#009a00',
        tint: '#009500',
        ink: '#000000',
        muted: '#000000',
        brand: '#000000',
        onBrand: '#ffffff',
      },
    }
    for (const t of [...Object.values(presets), green, gold, saturated]) {
      const p = pigments(t)
      const terminal = terminalStyle(t)
      for (const key of [
        'ink',
        'blue',
        'hint',
        'ok',
        'notice',
        'danger',
        'tone-jade',
        'tone-ocean',
        'tone-rust',
        'tone-iris',
      ] as const) {
        for (const bg of [p.surface, p.bar, p.selection, p.wash, p.hover, p.attention])
          expect(contrast(p[key], bg)).toBeGreaterThanOrEqual(4.5)
      }
      for (const color of [
        terminal.foreground,
        terminal.brightBlack,
        terminal.red,
        terminal.green,
        terminal.yellow,
        terminal.blue,
        terminal.magenta,
        terminal.cyan,
      ]) {
        expect(contrast(color, terminal.background)).toBeGreaterThanOrEqual(4.5)
      }
      expect(contrast(p['on-brand'], p.blue)).toBeGreaterThanOrEqual(4.5)
    }
    expect(current({ ...empty, current: 'constructor' }, true)).toBe(presets.dark)
    expect(current({ ...empty, current: 'dead.plugin' }, false)).toBe(presets.light)
  })

  it('keeps the same terminal and process across an appearance change and cancellation', async () => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    const openShell = vi.fn()
    vi.mocked(invoke).mockImplementation(async (_cmd, args) => {
      const m = (args as { method: string }).method
      if (m === 'theme.catalog') return initial
      if (m === 'term.open') {
        openShell()
        return { data: '', seq: 1, pid: 501 }
      }
      if (m !== 'term.feed') throw Error(m)
    })
    const ctx = {
      t: { id: 't', title: '测试', dir: 'temp' },
      open: vi.fn(),
      fail: vi.fn(),
    } as unknown as Context
    function Shell() {
      const [visible, set] = useState(true)
      return (
        <Lab.Provider value={{ ...ctx, modal: () => set(false) }}>
          <Special type="terminal" />
          {visible && <ThemeStudio />}
        </Lab.Provider>
      )
    }
    render(
      <AppearanceHost>
        <Shell />
      </AppearanceHost>,
    )
    await screen.findByText(/进程 501/)
    await screen.findByText('夜航')
    press('夜航')
    slider('代码字号', 17)
    expect(terminal.options.theme.background).toBe(presets.dark.colors.quiet)
    expect(terminal.options.fontSize).toBe(17)
    press('取消')
    expect(terminal.options.theme.background).toBe(presets.light.colors.quiet)
    expect(terminal.options.fontSize).toBe(13)
    expect(openShell).toHaveBeenCalledTimes(1)
    expect(terminal.create).toHaveBeenCalledTimes(1)
    expect(terminal.dispose).not.toHaveBeenCalled()
    expect(ctx.fail).not.toHaveBeenCalled()
  })
  it('changes a single hex value without rewriting JSON, including invalid fragments', async () => {
    const { call } = await start()
    press('编辑 JSON')
    const source = JSON.stringify(green, null, 3) + '  '
    edit(source)
    const prop = screen.getByLabelText('强调色 · brand')
    fireEvent.change(prop, { target: { value: '#183f27' } })
    const area = screen.getByLabelText('主题 JSON', { selector: 'textarea' }) as HTMLTextAreaElement
    const expected = source.replace(green.colors.brand, '#183F27')
    expect(area.value).toBe(expected)
    expect(call).not.toHaveBeenCalled()
    expect(css('blue')).toBe(presets.light.colors.brand)
    edit(expected + ' "brand": "#112233"')
    expect(screen.queryByLabelText('强调色 · brand')).toBeNull()
    edit(expected)
    press('检查并预览')
    await screen.findByText('已通过检查，应用后将保留这份主题。')
    expect(call).toHaveBeenCalledWith('theme.preview', { text: expected })
    expect(css('blue')).toBe('#183F27')
  })
  it('previews the whole document and restores even when system appearance changed mid-preview', async () => {
    const { call } = await start()
    expect(html.dataset.palette).toBe('ailab3.cobalt')
    press('赤陶')
    slider('正文字号', 19)
    slider('代码字号', 16)
    expect(css('read-size')).toBe('19px')
    expect(css('code-size')).toBe('16px')
    expect(css('read-font')).toContain('Songti')
    dark(true)
    expect(html.dataset.appearance).toBe('light')
    fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
    expect(html.dataset.palette).toBe('ailab3.nocturne')
    expect(css('read-size')).toBe('16px')
    expect(css('code-size')).toBe('13px')
    expect(call).not.toHaveBeenCalled()
    dark(false)
    expect(html.dataset.palette).toBe('ailab3.cobalt')
  })

  it('applies a file plus sizes once, persists a reopen, and does not reload the catalog on every slider', async () => {
    const { call, toast } = await start()
    vi.mocked(open).mockResolvedValueOnce('/new/theme.json')
    press('导入主题')
    await screen.findByText('已通过检查，应用后将保留这份主题。')
    expect(html.dataset.appearance).toBe('dark')
    expect(css('surface')).toBe(gold.colors.surface)
    expect(css('corner')).toBe('4px')
    expect(call).toHaveBeenCalledWith('theme.preview', { path: '/new/theme.json' })
    slider('代码字号', 15)
    slider('正文字号', 20)
    press('应用主题')
    await screen.findByText('重开')
    expect(call).toHaveBeenLastCalledWith('theme.save', {
      draft: { current: gold.id, installed: [gold], readingSize: 20, editorSize: 15 },
      revision: 'r1',
    })
    expect(toast).toHaveBeenCalledTimes(1)
    press('重开')
    expect(btn(gold.name).getAttribute('aria-pressed')).toBe('true')
    expect(css('code-size')).toBe('15px')
    expect(invoke).toHaveBeenCalledTimes(1)
    press('恢复默认')
    expect(css('code-size')).toBe('13px')
    expect(btn(gold.name)).toBeTruthy()
    press('取消')
    expect(css('code-size')).toBe('15px')
    expect(vi.mocked(call).mock.calls).toHaveLength(2)
  })

  it('stages an extension without saving and preserves the original list on dismissal', async () => {
    const { call } = await start(initial, green)
    expect(css('blue')).toBe(green.colors.brand)
    press('关闭主题设置')
    expect(html.dataset.palette).toBe(presets.light.id)
    expect(call).not.toHaveBeenCalled()
  })

  it('requires confirmation even on a same-version edit, and removal is reversible', async () => {
    const next = { ...green, name: '苇岸', radius: 4 }
    const { call } = await start({ ...initial, installed: [green], current: green.id })
    press('编辑 JSON')
    edit(JSON.stringify(next))
    press('检查并预览')
    await screen.findByText('替换并预览')
    expect(css('corner')).toBe('12px')
    expect(btn('应用主题').hasAttribute('disabled')).toBe(true)
    press('替换并预览')
    expect(css('corner')).toBe('4px')
    expect(btn('苇岸')).toBeTruthy()
    press('移除自定义主题')
    press('保留原版')
    expect(html.dataset.palette).toBe(green.id)
    press('移除自定义主题')
    press('确认移除')
    expect(html.dataset.palette).toBe(presets.light.id)
    press('取消')
    expect(css('corner')).toBe('12px')
    expect(html.dataset.palette).toBe(green.id)
    expect(call).toHaveBeenCalledTimes(1)
  })

  it('deduplicates equivalent JSON and does not install a copy of a shipped preset', async () => {
    const { call } = await start({ ...initial, current: 'dark' })
    press('编辑 JSON')
    const p = presets.light
    edit(JSON.stringify({ ...p, colors: Object.fromEntries(Object.entries(p.colors).reverse()) }))
    press('检查并预览')
    await screen.findByText('已选中相同的主题。')
    press('应用主题')
    await screen.findByText('重开')
    expect(call).toHaveBeenLastCalledWith('theme.save', {
      draft: { ...original, current: 'light', installed: [] },
      revision: 'r1',
    })
  })

  it('does not discard the source on invalid JSON or when consulting the packaged guide', async () => {
    const { call } = await start()
    press('编辑 JSON')
    edit('broken')
    call.mockRejectedValueOnce(Error('第 1 行格式有误'))
    press('检查并预览')
    await screen.findByText('第 1 行格式有误')
    press('制作指南')
    await screen.findByText('制作 AILab3 与 Adatom 共用的主题')
    press('返回编辑')
    const input = screen.getByLabelText('主题 JSON', { selector: 'textarea' }) as HTMLTextAreaElement
    expect(input.value).toBe('broken')
    edit('海'.repeat(11000))
    press('检查并预览')
    await screen.findByText('主题最多 32 KiB。')
    expect(call).toHaveBeenCalledTimes(1)
    press('返回预览')
    expect(html.dataset.palette).toBe(presets.light.id)
  })

  it('rejects a 25th install and preserves all installed themes on reset', async () => {
    const installed = Array.from({ length: 24 }, (_, i) => ({ ...green, id: 'other.p' + i }))
    const { call } = await start({ ...initial, installed }, gold)
    expect(screen.getByRole('alert').textContent).toContain('最多保存 24')
    press('恢复默认')
    press('应用主题')
    await screen.findByText('重开')
    expect(call).toHaveBeenLastCalledWith('theme.save', {
      draft: { ...original, installed },
      revision: 'r1',
    })
  })

  it('exports just the visible manifest, handles cancelled picker and shows file conflicts inline', async () => {
    const { call } = await start()
    dark(true)
    vi.mocked(open)
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce('/out')
      .mockResolvedValueOnce('/out')
    press('导出')
    await waitFor(() => expect(btn('导出').hasAttribute('disabled')).toBe(false))
    expect(call).not.toHaveBeenCalled()
    press('导出')
    await screen.findByText(/已导出 ok/)
    expect(call).toHaveBeenCalledWith('theme.export', { directory: '/out', manifest: presets.dark })
    call.mockRejectedValueOnce(Error('该版本的文件已存在'))
    press('导出')
    await screen.findByText('该版本的文件已存在')
    expect(html.dataset.palette).toBe(presets.dark.id)
    press('取消')
    expect(call).toHaveBeenCalledTimes(2)
  })

  it('retains the previous selection on save conflict and can reload the other change', async () => {
    const { call } = await start()
    press('夜航')
    call.mockRejectedValueOnce(Error('请重新载入后再编辑。'))
    press('应用主题')
    await screen.findByText('重新载入')
    expect(html.dataset.palette).toBe(presets.dark.id)
    vi.mocked(invoke).mockResolvedValueOnce({ ...initial, current: 'violet', revision: 'r9' })
    press('重新载入')
    await waitFor(() => expect(html.dataset.palette).toBe(presets.violet.id))
    press('取消')
    expect(html.dataset.palette).toBe(presets.violet.id)
  })

  it('does not reapply a late picker result after a window closes', async () => {
    const { call } = await start()
    let reply!: (v: string) => void
    vi.mocked(open).mockImplementationOnce(
      () =>
        new Promise((r) => {
          reply = r
        }),
    )
    press('导入主题')
    press('取消')
    await act(async () => reply('/later.json'))
    expect(call).not.toHaveBeenCalled()
    expect(html.dataset.palette).toBe(presets.light.id)
  })
})
