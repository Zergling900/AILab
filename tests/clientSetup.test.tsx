// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Lab, type Context } from '../src/api'
import ClientSetup from '../src/ClientSetup'
import Composer from '../src/Composer'

const scanned = {
  mode: 'on',
  platform: 'windows-x64',
  found: { gpt: true, claude: false, gemini: false, deepseek: false },
  packages: {
    gpt: { version: '1.2', size: 1024 ** 2 },
    claude: { version: '2.3', size: 2 * 1024 ** 2 },
    gemini: { version: '3.4', size: 3 * 1024 ** 2 },
  },
  busy: false,
  stopping: false,
  jobs: {},
}
const loading = {
  ...scanned,
  busy: true,
  jobs: { claude: { stage: 'download', received: 1024 ** 2 }, gemini: { stage: 'queued' } },
}

function lab(mode: 'ask' | 'on' | 'offline') {
  const call = vi.fn(async (_method: string, _payload?: unknown): Promise<unknown> => scanned)
  const modal = vi.fn()
  const sync = vi.fn(async () => {})
  const toast = vi.fn()
  const ctx = {
    call,
    sync,
    modal,
    toast,
    b: {
      clientMode: mode,
      providers: { gpt: { available: mode === 'on' } },
    },
    t: { id: 't', members: [{ id: 'gpt1', provider: 'gpt', name: 'GPT', enabled: 1 }] },
  } as unknown as Context
  return { ctx, call, sync, toast, modal }
}

function setup(mode: 'ask' | 'on' | 'offline' = 'ask') {
  const f = lab(mode)
  const use = vi.fn()
  const show = () =>
    render(
      <Lab.Provider value={f.ctx}>
        <ClientSetup onUse={use} />
      </Lab.Provider>,
    )
  return { ...f, use, show }
}
const button = (name: string | RegExp) => screen.getByRole('button', { name }) as HTMLButtonElement
const click = (name: string | RegExp) => fireEvent.click(button(name))
const choice = (name: RegExp) => screen.getByRole('checkbox', { name }) as HTMLInputElement

beforeEach(() => {
  localStorage.clear()
  if (!HTMLDialogElement.prototype.showModal)
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
  if (!HTMLDialogElement.prototype.close)
    HTMLDialogElement.prototype.close = function () {
      this.open = false
    }
})
afterEach(cleanup)

describe('第一次连接 AI', () => {
  it('欢迎页不预先探测，跳过后只保存本地模式', async () => {
    const { show, call, sync, modal } = setup()
    show()
    expect(screen.getByRole('dialog').getAttribute('open')).not.toBeNull()
    expect(document.activeElement).toBe(button('检测本机'))
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0)
    expect(call).not.toHaveBeenCalled()
    call.mockResolvedValueOnce({ ...scanned, mode: 'offline' })
    click('先记笔记')
    await waitFor(() => expect(modal).toHaveBeenCalledWith(null))
    expect(call.mock.calls.map(([k]) => k)).toEqual(['setup.skip'])
    expect(sync).toHaveBeenCalledOnce()
  })

  it('跳过后重开向导仍等人确认，关闭或按 Esc 不触发扫描', () => {
    const { show, call, modal } = setup('offline')
    show()
    expect(screen.getByText('连接 AI')).toBeTruthy()
    fireEvent(screen.getByRole('dialog'), new Event('cancel', { cancelable: true }))
    expect(call).not.toHaveBeenCalled()
    expect(modal).toHaveBeenCalledWith(null)
  })

  it('检测后不预选、不覆盖已有安装，只下载最终勾选的项目并显示大小', async () => {
    const { show, call } = setup()
    show()
    click('检测本机')
    await screen.findByText('Windows · x64')
    expect(call.mock.calls.map(([k]) => k)).toEqual(['refresh', 'setup.status'])
    expect(screen.getAllByRole('checkbox')).toHaveLength(2)
    expect(choice(/Claude Code/).checked).toBe(false)
    expect(choice(/Antigravity CLI/).checked).toBe(false)
    expect(screen.queryByRole('button', { name: /下载并安装/ })).toBeNull()
    expect(button('ChatGPT 检查登录')).toBeTruthy()
    fireEvent.click(choice(/Claude/))
    fireEvent.click(choice(/Antigravity/))
    expect(button(/下载并安装 2 项 · 5.0 MB/)).toBeTruthy()
    fireEvent.click(choice(/Claude/))
    call.mockResolvedValueOnce({ ...scanned, found: { ...scanned.found, gemini: true } })
    click(/下载并安装 1 项 · 3.0 MB/)
    await screen.findByRole('button', { name: 'Gemini 检查登录' })
    expect(call).toHaveBeenLastCalledWith('setup.install', { providers: ['gemini'] })
    expect(call).toHaveBeenCalledTimes(3)
    expect(choice(/Claude/).checked).toBe(false)
  })

  it('重开能看到进行中的下载，可以取消剩余队列，失败后允许明确重试', async () => {
    const { call, show } = setup('on')
    call.mockResolvedValueOnce(loading).mockResolvedValueOnce({
      ...scanned,
      jobs: {
        claude: { stage: 'error', error: '校验失败，未安装' },
        gemini: { stage: 'cancelled' },
      },
    })
    show()
    const bar = (await screen.findByRole('progressbar')) as HTMLProgressElement
    expect(bar.value / bar.max).toBe(0.5)
    expect(screen.getByText('等待中')).toBeTruthy()
    expect(button('ChatGPT 检查登录').disabled).toBe(true)
    click('取消操作')
    expect((await screen.findByRole('alert')).textContent).toContain('校验失败')
    expect(screen.getByText('已取消')).toBeTruthy()
    fireEvent.click(choice(/Claude Code/))
    click(/下载并安装/)
    await waitFor(() => expect(button('完成').disabled).toBe(false))
    expect(call.mock.calls.map(([k]) => k)).toEqual([
      'setup.status',
      'setup.cancel',
      'setup.install',
    ])
    expect(call).toHaveBeenLastCalledWith('setup.install', { providers: ['claude'] })
  })

  it('进度请求出错时允许重读，不重复下载', async () => {
    const { show, call, sync } = setup('on')
    call.mockResolvedValueOnce(loading).mockRejectedValueOnce(new Error('temporarily unavailable'))
    show()
    await screen.findByRole('button', { name: '重新读取进度' }, { timeout: 3000 })
    click('重新读取进度')
    await screen.findByRole('button', { name: '完成' })
    expect(call.mock.calls.map(([k]) => k)).toEqual([
      'setup.status',
      'setup.status',
      'setup.status',
    ])
    expect(sync).toHaveBeenCalledOnce()
  })

  it('登录检查、授权、选定成员分开操作，均不发送消息', async () => {
    const { show, call, use, modal } = setup('on')
    call
      .mockResolvedValueOnce(scanned)
      .mockResolvedValueOnce({ ...scanned, jobs: { gpt: { stage: 'signIn' } } })
      .mockResolvedValueOnce({ ...scanned, jobs: { gpt: { stage: 'signedIn' } } })
    show()
    await screen.findByRole('button', { name: 'ChatGPT 检查登录' })
    click('ChatGPT 检查登录')
    await screen.findByRole('button', { name: 'ChatGPT 去登录' })
    expect(call).toHaveBeenLastCalledWith('setup.check', { provider: 'gpt' })
    click('ChatGPT 去登录')
    await screen.findByText('已登录')
    expect(call).toHaveBeenLastCalledWith('setup.login', { provider: 'gpt' })
    expect(use).not.toHaveBeenCalled()
    click('使用 GPT 对话')
    expect(use).toHaveBeenCalledExactlyOnceWith('gpt1')
    expect(modal).toHaveBeenCalledWith(null)
    expect(call).toHaveBeenCalledTimes(3)
  })

  it('三家都已安装时直接提示检查登录，不再要求勾选或下载', async () => {
    const { show, call } = setup('on')
    call.mockResolvedValueOnce({
      ...scanned,
      found: { ...scanned.found, claude: true, gemini: true },
    })
    show()
    await screen.findByText(/工具都已安装/)
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0)
    expect(screen.getAllByRole('button', { name: /检查登录/ })).toHaveLength(3)
    expect(call.mock.calls.map(([k]) => k)).toEqual(['setup.status'])
  })

  it('不支持内置安装的平台只提供手动渠道和重新检测', async () => {
    const { show, call } = setup('on')
    call.mockResolvedValueOnce({ ...scanned, platform: '', packages: {} })
    show()
    await screen.findByText(/暂不支持内置下载/)
    expect(screen.queryAllByRole('checkbox')).toHaveLength(0)
    click('Antigravity CLI 官方指南')
    expect(call).toHaveBeenLastCalledWith('web.open', {
      url: 'https://antigravity.google/docs/install/?tab=cli',
    })
    expect(button('重新检测').disabled).toBe(false)
  })
})

describe('从笔记到对话', () => {
  for (const draft of [false, true])
    it(draft ? '已有笔记草稿不会偷偷改为发给 AI' : '没有草稿时才选中刚登录的成员', () => {
      const { ctx, toast, call, modal } = lab('offline')
      const sent = vi.fn()
      const compose = (member?: string) => (
        <Lab.Provider value={ctx}>
          <Composer sent={sent} preset={member ? { member, tick: 1 } : undefined} />
        </Lab.Provider>
      )
      const view = render(compose())
      const field = screen.getByLabelText('输入消息') as HTMLTextAreaElement
      expect(screen.getByText('笔记')).toBeTruthy()
      if (draft) fireEvent.change(field, { target: { value: '私有草稿' } })
      click('连接 AI')
      expect(modal).toHaveBeenCalledWith({ type: 'setup' })
      ctx.b.clientMode = 'on'
      ctx.b.providers.gpt.available = true
      view.rerender(compose('gpt1'))
      if (draft) {
        expect(screen.getByText('笔记')).toBeTruthy()
        expect(field.value).toBe('私有草稿')
        expect(toast).toHaveBeenCalledWith(expect.stringContaining('已保留当前草稿'))
        expect(localStorage.getItem('recipient-t')).toBeNull()
      } else {
        expect(screen.getByText('GPT')).toBeTruthy()
        expect(localStorage.getItem('recipient-t')).toBe('gpt1')
      }
      expect(call).not.toHaveBeenCalled()
      expect(sent).not.toHaveBeenCalled()
    })
})
