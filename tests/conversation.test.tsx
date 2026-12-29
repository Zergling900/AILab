// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { invoke } from '@tauri-apps/api/core'
import { Lab, type Context, type Job, type Message, type NodeInfo, type Page } from '../src/api'
import Chat from '../src/Chat'
import { groupTurns } from '../src/turns'

const { listen } = vi.hoisted(() => ({ listen: vi.fn() }))
vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }))
vi.mock('@tauri-apps/api/event', () => ({ listen }))

const members = (['gpt', 'claude', 'gemini'] as const).map((provider, i) => ({
  id: provider,
  provider,
  name: ['GPT', 'Claude', 'Gemini'][i],
  enabled: 1,
  topic: 'demo',
}))
function question(id: number, body: string, to = ['GPT']): Message {
  return {
    id,
    kind: 'user',
    body,
    author: '我',
    topic: 'demo',
    topic_title: '测试',
    ts: 1000 + id,
    clipped: false,
    pinned: false,
    meta: { batch: 'b' + id, to },
  }
}
function reply(
  q: Message,
  id: number,
  body: string,
  i = 0,
  part: Message['meta']['part'] = 'discussion',
  round = 1,
): Message {
  const m = members[i]
  return {
    ...q,
    id,
    kind: 'answer',
    body,
    author: m.name,
    meta: { batch: q.meta.batch, provider: m.provider, part, member: m.id, round },
  }
}

function fixture(rows: Message[], extra: Partial<Page> = {}, job?: Job, topics?: NodeInfo[]) {
  const page = { messages: rows, more: false, ...extra }
  const modal = vi.fn(),
    draft = vi.fn(),
    go = vi.fn(),
    toast = vi.fn(),
    fail = vi.fn(),
    call = vi.fn(),
    change = vi.fn().mockResolvedValue(undefined)
  const ctx = {
    b: {
      dataDir: 'conversation-test',
      topics,
      providers: Object.fromEntries(members.map((m) => [m.id, { available: true }])),
    },
    t: { id: 'demo', title: '演示', members, approvals: [] },
    call,
    modal,
    draft,
    go,
    toast,
    fail,
    change,
    job,
  } as unknown as Context
  const api = vi.mocked(invoke)
  api.mockImplementation(async (_, args: any) =>
    args.method === 'messages' ? page : { questions: [], more: false },
  )
  const panel = (jump?: number, version = 1) => (
    <Lab.Provider value={ctx}>
      <Chat version={version} jump={jump === undefined ? undefined : { id: jump, at: version }} />
    </Lab.Provider>
  )
  const ui = render(panel())
  return { ui, modal, draft, go, call, change, toast, fail, api, ctx, panel }
}

const first = question(1, '如何核对最早的实验数据？')
const second = question(4, '哪条结论容易误判？', ['GPT', 'Claude', 'Gemini'])
const answers = [
  reply(second, 5, 'Gemini 的补充', 2, 'advice'),
  reply(second, 6, 'Claude 的补充', 1, 'advice'),
  reply(second, 7, '汇总后的正文', 0, 'lead'),
]
const messages = [first, reply(first, 2, '最早的数据来自表格'), second, ...answers]
const scroll = vi.fn()
const saved = Element.prototype.scrollIntoView
const writeText = vi.fn()
const oldClipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard')
beforeEach(() => {
  vi.clearAllMocks()
  localStorage.clear()
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  Element.prototype.scrollIntoView = scroll
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
  listen.mockResolvedValue(vi.fn())
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  Element.prototype.scrollIntoView = saved
  if (oldClipboard) Object.defineProperty(navigator, 'clipboard', oldClipboard)
  else Reflect.deleteProperty(navigator, 'clipboard')
})

describe('按问题阅读', () => {
  it('本机笔记在正文后明确引用，不自动打开会话或发送内容', async () => {
    const { ui, draft, call } = fixture([{ ...first, kind: 'note', body: '仅本地 $E_0$' }])
    await waitFor(() => expect(ui.container.querySelector('.note .katex')).toBeTruthy())
    expect(screen.queryByRole('navigation', { name: '问题导航' })).toBeNull()
    fireEvent.click(screen.getByLabelText('引用到对话'))
    expect(draft).toHaveBeenCalledExactlyOnceWith('#1 ')
    expect(call).not.toHaveBeenCalled()
  })
  it('操作在正文后面，主答默认可见，切到谁就复制、引用、查看谁的原文', async () => {
    const { draft, change, ui } = fixture(messages)
    await screen.findByText('汇总后的正文')
    expect(screen.queryByText('Gemini 的补充')).toBeNull()
    const article = ui.container.querySelector('article[data-id="7"]')!
    await waitFor(() => expect(article.querySelector('.markdown')).toBeTruthy())
    const tools = article.querySelector('.row-actions')!
    expect(article.querySelector('.message-head .row-actions')).toBeNull()
    expect(
      article.querySelector('.markdown')?.compareDocumentPosition(tools)! &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(
      screen.getAllByRole('tab').map((x) => x.querySelector('.reply-name')?.textContent),
    ).toEqual(['GPT', 'Claude', 'Gemini'])
    fireEvent.click(screen.getByRole('tab', { name: /Claude/ }))
    await screen.findByText('Claude 的补充')
    expect(screen.queryByText('汇总后的正文')).toBeNull()
    const current = within(ui.container.querySelector<HTMLElement>('article[data-id="6"]')!)
    fireEvent.click(current.getByLabelText('拷贝原文'))
    expect(writeText).toHaveBeenCalledWith('Claude 的补充')
    fireEvent.click(current.getByLabelText('引用到对话'))
    expect(draft).toHaveBeenCalledWith('#6 ')
    fireEvent.click(current.getByLabelText('详细信息'))
    fireEvent.click(current.getByText('置顶为上下文'))
    expect(change).toHaveBeenCalledWith('pin', { id: 6, on: true })
    expect(await current.findByText('取消置顶')).toBeTruthy()
    fireEvent.keyDown(screen.getByRole('tab', { name: /Claude/ }), { key: 'ArrowRight' })
    expect(await screen.findByText('Gemini 的补充')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Claude/ }))
    const back = within(screen.getByRole('tabpanel'))
    fireEvent.click(back.getByLabelText('详细信息'))
    fireEvent.click(back.getByText('取消置顶'))
    expect(await back.findByText('置顶为上下文')).toBeTruthy()
    expect(change).toHaveBeenLastCalledWith('pin', { id: 6, on: false })
  })
  it('旧回答只有部分来源字段时仍可查看详情、置顶、返回原文', async () => {
    const answer = reply(first, 2, '带部分记录的结论')
    answer.meta.trace = { request: 1, messages: [1, 10], clipped: [10] }
    const { go, ui } = fixture([first, answer])
    await screen.findByText(answer.body)
    const tools = within(ui.container.querySelector<HTMLElement>('article[data-id="2"]')!)
    fireEvent.click(tools.getByLabelText('详细信息'))
    expect(tools.getByText('置顶为上下文')).toBeTruthy()
    expect(tools.getAllByText('#1')).toHaveLength(1)
    fireEvent.click(tools.getByText('#10⁕'))
    expect(go).toHaveBeenCalledWith('demo', 10)
    expect(tools.queryByText(/未提供/)).toBeNull()
  })
  it('问答内的 LaTeX 离线排版，切换和复制保留 TeX 原文', async () => {
    const q = question(18, String.raw`能量差 \(\Delta E\) 如何求？`, ['GPT', 'Claude'])
    const body = String.raw`下面是推导
\[
  \Delta E=\int_0^1 F(x)\,\mathrm{d}x
\]`
    const { ui } = fixture([q, reply(q, 19, '备用', 1, 'advice'), reply(q, 20, body, 0, 'lead')])
    await waitFor(() => expect(ui.container.querySelector('.mine .katex')).toBeTruthy())
    expect(ui.container.querySelector('.answer .katex-display')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Claude/ }))
    expect(ui.container.querySelector('.answer .katex-display')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: /GPT/ }))
    fireEvent.click(within(screen.getByRole('tabpanel')).getByLabelText('拷贝原文'))
    expect(writeText).toHaveBeenCalledWith(body)
  })
  it('长课题按问题定位到旧页，继续查看该问题的不同回答', async () => {
    const q = question(100, '本周的问题')
    const { api, call } = fixture([q, reply(q, 101, '本周的回答')], { more: true, hasBefore: true })
    api.mockImplementation(async (_, args: any) =>
      args.method === 'questions'
        ? { questions: [first, second, q], hasBefore: false, hasAfter: false }
        : { messages: [q, reply(q, 101, '本周的回答')], more: true, hasBefore: true },
    )
    call.mockResolvedValue({ messages, more: false, hasAfter: true })
    const mark = await screen.findByRole('button', { name: /跳到问题 #4 / })
    fireEvent.mouseEnter(mark)
    expect(screen.getByText(second.body)).toBeTruthy()
    fireEvent.click(mark)
    expect(await screen.findByText('汇总后的正文')).toBeTruthy()
    expect(call).toHaveBeenCalledExactlyOnceWith('messages', { around: 4 })
    expect(screen.getByText('后续记录')).toBeTruthy()
    expect(screen.getByText('回到最新')).toBeTruthy()
    fireEvent.click(screen.getByRole('tab', { name: /Gemini/ }))
    expect(await screen.findByText('Gemini 的补充')).toBeTruthy()
  })
  it('合并解除后移除旧课题的横杠和选择，别处同步不影响阅读', async () => {
    const root: NodeInfo = {
      id: 'demo',
      title: '当前',
      relation: 'root',
      parent: null,
      count: 4,
      imported: false,
      inherited: 0,
      pending: 0,
    }
    const child: NodeInfo = {
      ...root,
      id: 'child',
      title: '一层',
      parent: 'demo',
      relation: 'merge',
      count: 0,
    }
    const sub: NodeInfo = { ...child, id: 'sub', title: '二层', parent: 'child', count: 2 }
    const other: NodeInfo = { ...child, id: 'other', title: '独立子课题', relation: 'branch' }
    const merged = messages.map((m) =>
      m.id < 4 ? { ...m, topic: 'sub', topic_title: sub.title } : m,
    )
    const { ui, api, panel, ctx } = fixture(merged, {}, undefined, [root, child, sub, other])
    await screen.findByText('汇总后的正文')
    ctx.b.topics = [root, child, sub, { ...other, count: 1 }]
    ui.rerender(panel(undefined, 2))
    expect(api).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: /跳到问题 #1 / }))
    expect(await screen.findByText('最早的数据来自表格')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '选择消息 #2' }))
    ctx.b.topics = [root, { ...child, relation: 'branch' }, sub, other]
    api.mockResolvedValue({ messages: [second, ...answers], more: false })
    ui.rerender(panel(undefined, 3))
    await waitFor(() => expect(screen.queryByText('最早的数据来自表格')).toBeNull())
    expect(screen.queryByRole('button', { name: /跳到问题 #1 / })).toBeNull()
    expect(screen.queryByText('拆为子课题')).toBeNull()
    expect(await screen.findByText('汇总后的正文')).toBeTruthy()
  })
  it('点击横杠后即使同时发生后台同步，也先到达请求的位置', async () => {
    const current = question(100, '今天')
    const { api, call, ui, panel } = fixture([current], { more: true })
    api.mockImplementation(async (_, args: any) =>
      args.method === 'questions'
        ? { questions: [first, second, current], hasAfter: false, hasBefore: false }
        : { messages: [current], more: true },
    )
    let complete!: (p: Page) => void
    call.mockReturnValueOnce(new Promise<Page>((resolve) => (complete = resolve)))
    fireEvent.click(await screen.findByRole('button', { name: /跳到问题 #1 / }))
    ui.rerender(panel(undefined, 2))
    await act(async () => complete({ messages, more: false, hasAfter: true }))
    expect(await screen.findByText('最早的数据来自表格')).toBeTruthy()
    expect(ui.container.querySelector('[data-id="1"].highlight')).toBeTruthy()
  })
  it('翻到包含当前提问的历史页，回复完成后就地更新并保持阅读位置', async () => {
    const job: Job = {
      batch: second.meta.batch!,
      topic: 'demo',
      names: ['GPT', 'Claude'],
      phase: 'discussion',
      round: 1,
      rounds: 1,
      started: 1000,
      live: { claude: '正在斟酌' },
    }
    const { ui, panel, ctx, api, call } = fixture([first], { more: true }, job)
    call.mockResolvedValueOnce({ messages: [second], more: true, hasBefore: true, hasAfter: false })
    await screen.findByText(first.body)
    ui.rerender(panel(4))
    await screen.findByText(second.body)
    fireEvent.click(screen.getByRole('tab', { name: /Claude/ }))
    expect(await screen.findByText('正在斟酌')).toBeTruthy()
    const timeline = ui.container.querySelector('.timeline')!
    timeline.scrollTop = 56
    api.mockImplementation(async (_, args: any) =>
      args.method === 'questions'
        ? { questions: [first, second], more: false }
        : { messages: [second, ...answers], more: true, hasBefore: true, hasAfter: false },
    )
    ctx.job = undefined
    ui.rerender(panel(undefined, 2))
    expect(await screen.findByText('Claude 的补充')).toBeTruthy()
    expect(screen.queryByText('正在斟酌')).toBeNull()
    expect(timeline.scrollTop).toBe(56)
    expect(screen.getByText('回到最新')).toBeTruthy()
  })
  it('导航先滚过当前已载入的横杠，再请求索引的前一页，不跳过屏幕外的问题', async () => {
    const { api, ui } = fixture(messages, { more: true, hasBefore: true })
    api.mockImplementation(async (_, args: any) =>
      args.method === 'questions'
        ? { questions: [first, second], hasBefore: true, hasAfter: false }
        : { messages, more: true },
    )
    const older = await screen.findByRole('button', { name: '更早的问题' })
    const ticks = ui.container.querySelector('.question-ticks')!
    Object.defineProperty(ticks, 'clientHeight', { value: 72 })
    Object.defineProperty(ticks, 'scrollHeight', { value: 180 })
    ticks.scrollTop = 108
    fireEvent.click(older)
    expect(ticks.scrollTop).toBe(54)
    expect(api.mock.calls).toHaveLength(2)
    fireEvent.click(older)
    expect(ticks.scrollTop).toBe(0)
    fireEvent.click(older)
    await waitFor(() =>
      expect(api).toHaveBeenLastCalledWith('rpc', {
        method: 'questions',
        params: { topic: 'demo', limit: 80, before: 1 },
      }),
    )
  })
  it('同轮的多位成员只显示一个流式回复，过滤其他批次', async () => {
    const job: Job = {
      batch: second.meta.batch!,
      topic: 'demo',
      names: ['GPT', 'Claude'],
      phase: 'discussion',
      round: 1,
      rounds: 1,
      started: 1000,
      live: { gpt: 'GPT 的起草内容' },
    }
    const { ui, api, panel, ctx } = fixture([second], {}, job)
    await screen.findByText('GPT 的起草内容')
    const send = (batch: string, text: string) =>
      act(() =>
        listen.mock.calls.at(-1)![1]({
          payload: {
            event: 'draft',
            payload: { member: 'claude', batch, text, round: 1, topic: 'demo' },
          },
        }),
      )
    send(job.batch, 'Claude 的起草内容')
    send('other', '串台')
    expect(screen.queryByText('Claude 的起草内容')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: /Claude/ }))
    expect(await screen.findByText('Claude 的起草内容')).toBeTruthy()
    expect(screen.queryByText('GPT 的起草内容')).toBeNull()
    expect(ui.container.querySelectorAll('.live-body')).toHaveLength(1)
    // Leaving the bottom to pick an in-progress member should not strand its draft.
    api.mockResolvedValue({ messages: [second, ...answers], more: false })
    ctx.job = undefined
    ui.rerender(panel(undefined, 2))
    expect(await screen.findByText('Claude 的补充')).toBeTruthy()
    expect(screen.queryByText('Claude 的起草内容')).toBeNull()
    ui.unmount()
    fixture([second, ...answers])
    expect(await screen.findByText('Claude 的补充')).toBeTruthy()
  })
  it('旧课题只按明确的人类问题及引用聚合，保持无关资料、任务和系统事件可见', async () => {
    const legacy = { legacy: true, kind: 'say' }
    const q: Message = { ...first, origin: 75, meta: legacy }
    function old(id: number, author: string, refs: number[]): Message {
      return {
        ...q,
        id,
        kind: 'archive',
        body: '旧发言 ' + id,
        origin: 75 + id,
        author,
        meta: { ...legacy, refs },
      }
    }
    const rows = [
      { ...q, id: 900, meta: { ...legacy, kind: 'system' } },
      q,
      old(2, '甲', [75]),
      old(3, '乙', [75]),
      old(4, '甲', [76]),
      old(5, '甲', [75]),
      { ...old(6, '丙', [75]), topic: 'other' },
      { ...old(7, '丁', [75]), meta: { ...legacy, refs: [75], op: 'claim' } },
    ]
    expect(groupTurns(rows).map((x) => x.rows.map((r) => r.id))).toEqual([
      [900],
      [2, 3, 5],
      [4],
      [6],
      [7],
    ])
    fixture(rows)
    await screen.findByText('旧发言 2')
    expect(screen.getAllByRole('button', { name: /跳到问题/ })).toHaveLength(1)
    expect(screen.getAllByRole('tab')).toHaveLength(3)
    fireEvent.click(screen.getByRole('tab', { name: '甲 · #5' }))
    expect(await screen.findByText('旧发言 5')).toBeTruthy()
    expect(screen.queryByText('旧发言 2')).toBeNull()
    for (const n of [4, 6, 7]) expect(screen.getByText('旧发言 ' + n)).toBeTruthy()
  })
  it('保留批次编号即可成组，导入对话不并入相邻文档', () => {
    const native = { ...answers[0], meta: { batch: second.meta.batch } }
    const stamp = {
      name: 'demo.txt',
      format: '对话',
      location: '',
      index: 1,
      url: '',
      originalTime: false,
    }
    const imported: Message = { ...first, id: 19, kind: 'archive', meta: { imported: stamp } }
    const a = { ...imported, id: 20, author: '第三方', meta: { imported: { ...stamp, index: 2 } } }
    const b = { ...a, id: 21, meta: { imported: { ...stamp, name: 'doc2', index: 3 } } }
    expect(
      groupTurns([second, native, imported, a, b]).map((g) => [g.id, g.rows.map((r) => r.id)]),
    ).toEqual([
      [4, [5]],
      [19, [20]],
      [21, [21]],
    ])
  })
  it('触控板横移不截获可滚动代码、表格和公式，一次惯性滑动只切一个成员', async () => {
    const q = question(1, '测试手势', ['GPT', 'Claude', 'Gemini'])
    const body = [
      '```text\nlong\n```',
      '|引用|数据|\n|-|-|\n|项目|测量|',
      '$\\frac{' + 'x+'.repeat(60) + '1}{y}$',
      '$$\\int_0^1 f(x)\\, dx$$',
    ].join('\n\n')
    const { ui } = fixture([
      q,
      reply(q, 2, body),
      reply(q, 3, '第二位', 1),
      reply(q, 4, '第三位', 2),
    ])
    await waitFor(() => expect(ui.container.querySelector('pre')).toBeTruthy())
    for (const selector of ['pre', '.table-scroll', 'p > .katex', '.katex-display']) {
      const scroller = ui.container.querySelector<HTMLElement>(selector)!
      scroller.style.overflowX = 'auto'
      Object.defineProperty(scroller, 'scrollWidth', { value: 900 })
      Object.defineProperty(scroller, 'clientWidth', { value: 280 })
      fireEvent.wheel(scroller.lastElementChild!, { deltaX: 82, deltaY: 1 })
      expect(screen.getByRole('tab', { selected: true }).textContent).toContain('GPT')
    }
    const deck = ui.container.querySelector('.reply-deck')!
    fireEvent.wheel(deck, { deltaX: 25, deltaY: 141 })
    expect(screen.getByRole('tab', { selected: true }).textContent).toContain('GPT')
    fireEvent.wheel(deck, { deltaX: 63, deltaY: 2 })
    fireEvent.wheel(deck, { deltaX: 130, deltaY: 1 })
    expect(await screen.findByText('第二位')).toBeTruthy()
    expect(screen.queryByText('第三位')).toBeNull()
  })
  it('之前的问答可以单独打开、收起，点击小横杠可定位并展开', async () => {
    const { ui } = fixture(messages)
    await screen.findByText('汇总后的正文')
    expect(screen.queryByText('最早的数据来自表格')).toBeNull()
    const rail = screen.getByRole('navigation', { name: '问题导航' })
    const q = within(rail).getByRole('button', { name: /如何核对最早/ })
    fireEvent.click(q)
    expect(await screen.findByText('最早的数据来自表格')).toBeTruthy()
    expect(ui.container.querySelector('[data-id="1"].highlight')).toBeTruthy()
    expect(scroll).toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '收起问答 #1' }))
    expect(screen.queryByText('最早的数据来自表格')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: /展开全部问答/ }))
    expect(screen.getByText('最早的数据来自表格')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /收起之前的问答/ }))
    expect(screen.queryByText('最早的数据来自表格')).toBeNull()
    expect(screen.getByText('汇总后的正文')).toBeTruthy()
  })
  it('从编号跳到收起且未选中的意见，保留同轮原文与选择，重开时不重复调用模型', async () => {
    const q = question(9, '接着想一下')
    const rows = [...messages, q, reply(q, 10, '后来又有新结论')]
    const { ui, panel, call } = fixture(rows)
    await screen.findByText('后来又有新结论')
    ui.rerender(panel(5))
    expect(await screen.findByText('Gemini 的补充')).toBeTruthy()
    expect(screen.queryByText('汇总后的正文')).toBeNull()
    expect(call).not.toHaveBeenCalled()
    ui.unmount()
    const again = fixture(rows)
    expect(await screen.findByText('Gemini 的补充')).toBeTruthy()
    expect(again.call).not.toHaveBeenCalled()
    expect(JSON.stringify(localStorage)).not.toContain('Gemini 的补充')
  })
  it('一轮互评只展示所选成员，保留前一轮原文和报错，触摸手势不会跨轮', async () => {
    const rows = [
      second,
      reply(second, 5, '第一轮 GPT'),
      reply(second, 6, '第一轮 Claude', 1),
      reply(second, 7, '第二轮 GPT', 0, 'discussion', 2),
      { ...reply(second, 8, '第二轮连接中断', 1, 'discussion', 2), kind: 'error' },
    ]
    const { ui } = fixture(rows)
    await screen.findByText('第二轮 GPT')
    expect(screen.queryByText('第一轮 GPT')).toBeNull()
    expect(screen.getByRole('tab', { name: /Claude.*未能回复/ })).toBeTruthy()
    const surface = ui.container.querySelector('.reply-deck')!
    fireEvent.touchStart(surface, { touches: [{ clientX: 156, clientY: 44 }] })
    fireEvent.touchEnd(surface, { changedTouches: [{ clientX: 41, clientY: 50 }] })
    expect(await screen.findByText(/第二轮连接中断/)).toBeTruthy()
    fireEvent.change(screen.getByRole('combobox', { name: '讨论轮次' }), { target: { value: '1' } })
    expect(await screen.findByText('第一轮 Claude')).toBeTruthy()
    expect(screen.queryByText('第二轮 GPT')).toBeNull()
  })
})
