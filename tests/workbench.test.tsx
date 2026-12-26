// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, vi, expect } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Lab, type Context, type Member, type Modal } from '../src/api'
import Composer from '../src/Composer'
import { Files } from '../src/Files'
import Markdown from '../src/Markdown'
import Drawer from '../src/Drawer'

const members: Member[] = (['gpt', 'claude', 'gemini', 'deepseek'] as const).map((provider, i) => ({
  provider,
  name: ['GPT', 'Claude', 'Gemini', 'DeepSeek'][i],
  model: 'sample',
  enabled: 1,
  topic: 'lab',
  id: provider,
  effort: 'low',
}))
function mockLab() {
  const call = vi.fn(async (_method: string, _params?: any): Promise<any> => 'ok')
  const modal = vi.fn((_m: Modal | null) => {})
  const sync = vi.fn(async () => {})
  const toast = vi.fn()
  const fail = vi.fn()
  const open = vi.fn()
  const ctx = {
    b: { providers: Object.fromEntries(members.map((m) => [m.provider, { available: true }])) },
    t: { id: 'lab', members },
    call,
    modal,
    sync,
    toast,
    fail,
    open,
  } as unknown as Context
  return { ctx, call, modal, sync, toast, fail, open }
}
function composer(preset?: { file: string; tick: number }) {
  const test = mockLab()
  const sent = vi.fn()
  const rendered = render(
    <Lab.Provider value={test.ctx}>
      <Composer sent={sent} preset={preset} />
    </Lab.Provider>,
  )
  const input = screen.getByLabelText('输入消息') as HTMLTextAreaElement
  const write = (value: string) => fireEvent.change(input, { target: { value } })
  const enter = (opts = {}) => fireEvent.keyDown(input, { key: 'Enter', ...opts })
  return { ...test, sent, rendered, input, write, enter }
}

beforeEach(() => {
  localStorage.clear()
})
afterEach(() => {
  cleanup()
})

describe('有意发送与额度', () => {
  it('拼音选词与换行不发送，连按回车只发送一次', async () => {
    const { input, write, enter, call, sent } = composer()
    write('核对')
    fireEvent.compositionStart(input)
    enter()
    fireEvent.compositionEnd(input)
    enter({ keyCode: 229 })
    enter({ shiftKey: true })
    expect(call).not.toHaveBeenCalled()
    enter()
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(1))
    expect(call).toHaveBeenCalledTimes(1)
    expect(call).toHaveBeenCalledWith(
      'send',
      expect.objectContaining({ recipients: ['gpt'], paid: false, auto: false, previewed: true }),
    )
    expect(input.value).toBe('')
  })
  it('开头点名独立于正文和粘贴的对话，名单与调用次数一致', async () => {
    const { write, enter, call, sent, modal } = composer()
    write('@Claude、@Gemini请核实。以下只是引文：@全体 和 @DeepSeek')
    fireEvent.click(screen.getByLabelText('讨论轮数'))
    fireEvent.click(screen.getByText('2 轮'))
    expect(screen.getByText('2 轮 · 最多 4 次')).toBeTruthy()
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(call).toHaveBeenCalledWith(
      'send',
      expect.objectContaining({ recipients: ['claude', 'gemini'], rounds: 2, auto: false }),
    )
    expect(modal).not.toHaveBeenCalled()
  })
  it('拼错的成员名不会回退到默认成员', () => {
    const { write, enter, call, toast } = composer()
    write('@Cluade 复核')
    enter()
    expect(call).not.toHaveBeenCalled()
    expect(toast).toHaveBeenCalledWith(expect.stringContaining('点名'))
  })
  it('付费通道逐次确认，取消不发送', async () => {
    const { write, enter, call, modal, sent } = composer()
    write('@DeepSeek 讨论')
    enter()
    expect(call).not.toHaveBeenCalled()
    const gate = modal.mock.calls[0][0]
    expect(gate?.type).toBe('pay')
    expect(gate?.body).toContain('1 次')
    await act(async () => {
      gate?.yes?.()
    })
    expect(sent).toHaveBeenCalledOnce()
    expect(call).toHaveBeenCalledWith(
      'send',
      expect.objectContaining({ paid: true, recipients: ['deepseek'] }),
    )
    write('@DeepSeek 继续')
    enter()
    expect(modal).toHaveBeenCalledTimes(2)
    expect(call).toHaveBeenCalledTimes(1)
  })
  it('授权一次后回到先审阅，附件不随下一次发送', async () => {
    const { call, write, enter, sent } = composer({ file: 'params.in', tick: 1 })
    fireEvent.click(screen.getByText('先审阅'))
    fireEvent.click(screen.getByRole('switch'))
    write('修改参数')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(1))
    expect(call.mock.calls[0][1]).toMatchObject({ auto: true, files: ['params.in'] })
    write('回顾')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(2))
    expect(call.mock.calls[1][1]).toMatchObject({ auto: false, files: [] })
  })
  it('本地笔记在重新打开时仍保留隐私选项，即使内容点名付费成员', async () => {
    const first = composer({ file: 'a.txt', tick: 1 })
    fireEvent.click(screen.getByTitle('选择成员或仅记录'))
    fireEvent.click(screen.getByText('仅记笔记'))
    first.write('@DeepSeek 尚不分享')
    first.rendered.unmount()
    const { modal, input, enter, sent, call } = composer()
    expect(input.value).toBe('@DeepSeek 尚不分享')
    expect(screen.getByLabelText('保存笔记')).toBeTruthy()
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledOnce())
    expect(modal).not.toHaveBeenCalled()
    expect(call).toHaveBeenCalledWith(
      'send',
      expect.objectContaining({ note: true, recipients: [], files: [], auto: false, paid: false }),
    )
    expect(screen.getByLabelText('发送')).toBeTruthy()
  })
  it('引擎拒绝时输入仍在，不会自动重试', async () => {
    const { input, write, enter, fail, call } = composer()
    call.mockRejectedValueOnce(new Error('上限'))
    write('保留问题')
    enter()
    await waitFor(() => expect(fail).toHaveBeenCalledOnce())
    expect(input.value).toBe('保留问题')
    expect(call).toHaveBeenCalledOnce()
    expect(localStorage.getItem('draft-lab')).toBe('保留问题')
  })
})
describe('按需读取课题', () => {
  it('任务逐页读取，查看已完成时重新从最新一页开始', async () => {
    const { ctx, call } = mockLab()
    const rows = Array.from({ length: 49 }, (_, i) => ({
      id: 101 - i,
      state: 'open',
      title: '样例' + i,
      topic: 'lab',
    }))
    call
      .mockResolvedValueOnce(rows)
      .mockResolvedValueOnce(rows.slice(48))
      .mockResolvedValueOnce([{ ...rows[0], state: 'done', title: '已完成任务' }])
    render(
      <Lab.Provider value={ctx}>
        <Drawer type="tasks" dirty={vi.fn()} version={1} />
      </Lab.Provider>,
    )
    await screen.findByText('样例47')
    expect(screen.queryByText('样例48')).toBeNull()
    expect(call.mock.calls[0]).toEqual([
      'task.list',
      expect.objectContaining({ active: true, limit: 49 }),
    ])
    fireEvent.click(screen.getByText('较早条目'))
    await screen.findByText('样例48')
    expect(call.mock.calls[1][1].before).toBe(rows[47].id)
    fireEvent.click(screen.getByText('显示已完成'))
    await screen.findByText('已完成任务')
    expect(call.mock.calls[2][1]).toMatchObject({ active: false, before: undefined })
  })
  it('筛选条件传到数据库，能查到不在最初页面的证据', async () => {
    const { ctx, call } = mockLab()
    ctx.t.pins = []
    call.mockImplementation(async (method, params) => {
      if (method === 'memory.status') return { version: 1, members: [] }
      if (method !== 'knowledge.list') throw Error('意外读取 ' + method)
      return params.category === 'evidence'
        ? [{ id: 1, body: '很早的证据', sources: [7], category: 'evidence', active: 1, topic: 'lab' }]
        : []
    })
    render(
      <Lab.Provider value={ctx}>
        <Drawer type="knowledge" dirty={vi.fn()} version={1} />
      </Lab.Provider>,
    )
    await screen.findByText(/将重要发言保存/)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'evidence' } })
    await screen.findByText('很早的证据')
    expect(call).toHaveBeenCalledWith(
      'knowledge.list',
      expect.objectContaining({ category: 'evidence', active: true }),
    )
  })
})

describe('资料可控', () => {
  it('本机有草稿且磁盘已改变时阻止保存和附加', async () => {
    const { ctx, call } = mockLab()
    localStorage.setItem('file-lab-note.md', JSON.stringify({ base: 'previous', text: '恢复的版本' }))
    call
      .mockResolvedValueOnce([{ path: 'note.md', size: 12, ts: 0 }])
      .mockResolvedValueOnce({ text: '新的磁盘内容', hash: 'changed', versions: [] })
    const dirty = vi.fn()
    render(
      <Lab.Provider value={ctx}>
        <Files dirty={dirty} />
      </Lab.Provider>,
    )
    fireEvent.click(await screen.findByText('note.md'))
    expect(((await screen.findByLabelText('编辑课题文件')) as HTMLTextAreaElement).value).toBe(
      '恢复的版本',
    )
    expect(screen.getByRole('alert').textContent).toContain('阻止覆盖')
    expect((screen.getByLabelText('保存 ⌘S') as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByLabelText('加入本轮对话') as HTMLButtonElement).disabled).toBe(true)
    fireEvent.keyDown(window, { metaKey: true, key: 's' })
    expect(call).toHaveBeenCalledTimes(2)
    expect(dirty).toHaveBeenCalledWith(true)
  })
  it('未受信任的 Markdown 不嵌入外部图片、HTML 或可执行链接', () => {
    const { ctx, call } = mockLab()
    const { container } = render(
      <Lab.Provider value={ctx}>
        <Markdown
          value={
            '![远程](https://example.org/img.png) <iframe src="https://example.org"></iframe> [外部资料](https://example.org/a) [本机](file:///tmp/data) $x^2$'
          }
        />
      </Lab.Provider>,
    )
    expect(container.querySelector('img,iframe,a')).toBeNull()
    expect(container.querySelector('.katex')).toBeTruthy()
    expect(call).not.toHaveBeenCalled()
    fireEvent.click(screen.getByText('外部资料'))
    expect(call).toHaveBeenCalledWith('web.open', { url: 'https://example.org/a' })
  })
})
