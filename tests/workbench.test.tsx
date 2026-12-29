// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, vi, expect } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Lab, type Context, type Member, type Modal, type Message } from '../src/api'
import Chat from '../src/Chat'
import { defaultReply, groupTurns, orderedReplies } from '../src/turns'
import { invoke } from '@tauri-apps/api/core'
import Composer from '../src/Composer'
import { Files } from '../src/Files'
import Markdown from '../src/Markdown'
import Drawer from '../src/Drawer'
import Sidebar from '../src/Sidebar'
import { desk, saveDesk, saveChatPlace, saveFilePlace, chatPlace, filePlace } from '../src/resume'

vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }))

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
  const draft = vi.fn()
  const go = vi.fn()
  const ctx = {
    b: { providers: Object.fromEntries(members.map((m) => [m.provider, { available: true }])) },
    t: { id: 'lab', members, approvals: [] },
    draft,
    go,
    call,
    modal,
    sync,
    toast,
    fail,
    open,
  } as unknown as Context
  return { ctx, call, modal, sync, toast, fail, open, draft, go }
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

describe('对话与进展', () => {
  it('从导航跳至旧记录后可直接引用，回到最新不会带入旧任务或发送消息', async () => {
    const { ctx, call, draft } = mockLab()
    const msg = {
      topic: 'lab',
      id: 12,
      author: '旧资料',
      ts: 1,
      meta: {},
      kind: 'archive',
      body: '早期记录',
    }
    const guide = { ...msg, id: 35, author: '研究导航', kind: 'guide', body: '[早期记录](#12)' }
    call.mockResolvedValue({ messages: [msg], more: false })
    vi.mocked(invoke).mockResolvedValue({ messages: [guide], archived: true, more: true })
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    const scroll = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = vi.fn()
    try {
      const ui = render(
        <Lab.Provider value={ctx}>
          <Chat version={1} jump={{ id: 12, at: 1 }} />
        </Lab.Provider>,
      )
      fireEvent.click(await screen.findByRole('button', { name: '接着问 #12' }))
      expect(draft).toHaveBeenCalledExactlyOnceWith('#12 ')
      expect(call).toHaveBeenCalledExactlyOnceWith('messages', { around: 12 })
      fireEvent.click(screen.getByText('回到最新'))
      expect(await screen.findByText('翻看迁入前的原始记录')).toBeTruthy()
      expect(screen.queryByText('接着问 #12')).toBeNull()
      expect(call).toHaveBeenCalledTimes(1)
      ui.unmount()
    } finally {
      Element.prototype.scrollIntoView = scroll
      vi.unstubAllGlobals()
      vi.mocked(invoke).mockReset()
    }
  })
  it('导航只跳到当前课题内的原文编号', () => {
    const { ctx, go, call } = mockLab()
    render(
      <Lab.Provider value={ctx}>
        <Markdown value="[原始记录](#17) [无效](#17x)" />
      </Lab.Provider>,
    )
    fireEvent.click(screen.getByText('原始记录'))
    fireEvent.click(screen.getByText('无效'))
    expect(go).toHaveBeenCalledExactlyOnceWith('lab', 17)
    expect(call).not.toHaveBeenCalled()
  })

  it('侧栏显示完整的产品名，包含在不同元素中拼接的文字', () => {
    const { ctx } = mockLab()
    Object.assign(ctx.b, { busy: [], topics: [] })
    const { container } = render(
      <Lab.Provider value={ctx}>
        <Sidebar />
      </Lab.Provider>,
    )
    expect(container.querySelector('.sidebar .brand b')?.textContent).toBe('AILab')
  })

  it('合并的旧课题默认收拢，展开后可以访问原课题，普通分支仍可见', () => {
    const { ctx, go } = mockLab()
    Object.assign(ctx.b, {
      busy: [],
      topics: [
        { id: 'lab', title: '主线', parent: null, relation: 'root' },
        { id: 'child', title: '旧课题', parent: 'lab', relation: 'merge' },
        { id: 'second', title: '另一个方向', parent: null, relation: 'root' },
        { id: 'branch', title: '新分支', parent: 'second', relation: 'branch' },
      ],
    })
    render(
      <Lab.Provider value={ctx}>
        <Sidebar />
      </Lab.Provider>,
    )
    expect(screen.queryByText('旧课题')).toBeNull()
    expect(screen.getByText('新分支')).toBeTruthy()
    fireEvent.click(screen.getByTitle('展开'))
    fireEvent.click(screen.getByText('旧课题'))
    expect(go).toHaveBeenCalledWith('child')
  })

  it('二进制资料可以在访达定位，不作为小文本添加到对话', async () => {
    const { ctx, call } = mockLab()
    call.mockImplementation(async (method) =>
      method === 'files' ? [{ path: 'fig.pdf', size: 12345, ts: 0 }] : undefined,
    )
    render(
      <Lab.Provider value={ctx}>
        <Files dirty={vi.fn()} />
      </Lab.Provider>,
    )
    fireEvent.click(await screen.findByTitle('在访达中显示'))
    expect(call).toHaveBeenCalledWith('file.locate', { path: 'fig.pdf' })
    expect(screen.queryByLabelText('加入本轮对话')).toBeNull()
  })
  it('同课题同批次的独立意见跟随主答，失败和跳过仍可查阅，交错的原文不丢失', () => {
    function msg(id: number, kind: string, part: string, batch = 'b', topic = 'lab') {
      return { id, topic, kind, meta: { part, batch } } as Message
    }
    const first = msg(1, 'answer', 'advice')
    const skip = msg(2, 'skip', 'advice')
    const err = msg(3, 'error', 'advice')
    const last = msg(4, 'answer', 'lead')
    const groups = groupTurns([first, skip, err, last])
    expect(groups).toEqual([{ id: 1, rows: [first, skip, err, last] }])
    expect(defaultReply(orderedReplies(groups[0])).row).toBe(last)
    for (const end of [msg(4, 'error', 'lead'), msg(4, 'skip', 'lead')]) {
      const [g] = groupTurns([first, skip, err, end])
      expect(defaultReply(orderedReplies(g)).row).toBe(first)
      expect(g.rows).toEqual([first, skip, err, end])
    }
    for (const end of [msg(4, 'answer', 'lead', 'b', 'other'), msg(4, 'answer', 'lead', 'later')]) {
      expect(groupTurns([first, skip, err, end]).map((g) => g.rows)).toEqual([
        [first, skip, err],
        [end],
      ])
    }
    const unrelated = msg(2, 'archive', '')
    expect(groupTurns([first, unrelated, err, last]).map((g) => g.rows)).toEqual([
      [first, err, last],
      [unrelated],
    ])
  })
  it('进展显示可追溯原文，接着问只进入草稿', async () => {
    const { ctx, call, open, draft, go } = mockLab()
    call.mockImplementation(async (method) =>
      method === 'memory.status'
        ? { version: 0, members: [] }
        : {
            request: { id: 2, body: '帮我检查', ts: 1234, batch: 'b' },
            replies: [
              { id: 4, kind: 'answer', body: '仅在原文中展示的意见', author: 'Claude', ts: 1346 },
              { id: 3, kind: 'answer', part: 'lead', body: '待核实', author: 'GPT', ts: 1345 },
            ],
            records: [{ id: 1, category: 'risk', body: '温度未知', sources: [2], topic: 'lab' }],
          },
    )
    render(
      <Lab.Provider value={ctx}>
        <Drawer type="progress" version={1} dirty={() => {}} />
      </Lab.Provider>,
    )
    fireEvent.click(await screen.findByText('待核实'))
    expect(go).toHaveBeenCalledWith('lab', 3)
    expect(screen.queryByText('仅在原文中展示的意见')).toBeNull()
    fireEvent.click(screen.getByTitle('查看原文 #4'))
    expect(go).toHaveBeenCalledWith('lab', 4)
    expect(screen.getByText('温度未知')).toBeTruthy()
    fireEvent.click(screen.getByText('接着问'))
    expect(draft).toHaveBeenCalledWith('#3 ')
    fireEvent.click(screen.getByText('研究记录'))
    fireEvent.click(screen.getByText('待办清单'))
    expect(open.mock.calls).toEqual([['knowledge'], ['tasks']])
    expect(call.mock.calls.map((a) => a[0]).sort()).toEqual(['memory.status', 'progress'])
  })
})

describe('有意发送与额度', () => {
  it('按点名顺序主答，去重，后续只发给主答', async () => {
    const { write, enter, call, sent } = composer()
    write('@Gemini @GPT @Claude @GPT 帮我找反例')
    expect(screen.getByText('Gemini 主答 · GPT、Claude 先独立核对')).toBeTruthy()
    expect(screen.getByText('计划 3 次')).toBeTruthy()
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(1))
    expect(call.mock.calls[0][1]).toMatchObject({
      recipients: ['gemini', 'gpt', 'claude'],
      lead: 'gemini',
      rounds: 1,
      auto: false,
    })
    expect(localStorage.getItem('recipient-lab')).toBe('gemini')
    write('继续')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(2))
    expect(call.mock.calls[1][1]).toMatchObject({ recipients: ['gemini'], rounds: 1 })
    expect(call.mock.calls[1][1].lead).toBeUndefined()
  })
  it('点名全体不改主答，仍须逐次确认付费收件人', async () => {
    const { write, enter, call, modal } = composer()
    write('@Claude @全体 复核')
    expect(screen.getByText('Claude 主答 · GPT、Gemini、DeepSeek 先独立核对')).toBeTruthy()
    enter()
    expect(call).not.toHaveBeenCalled()
    const gate = modal.mock.calls[0][0]
    expect(gate?.body).toContain('1 次')
    await act(async () => {
      gate?.yes?.()
    })
    expect(call.mock.calls[0][1]).toMatchObject({
      lead: 'claude',
      recipients: ['claude', 'gpt', 'gemini', 'deepseek'],
      paid: true,
    })
  })
  it('有意选择各自答时不汇总，不把多人选择带到下一次', async () => {
    const { write, enter, call, sent } = composer()
    fireEvent.click(screen.getByTitle('选择成员或仅记录'))
    fireEvent.click(screen.getByText('Gemini'))
    fireEvent.click(screen.getByText('Claude'))
    fireEvent.click(screen.getByTitle('选择成员或仅记录'))
    expect(screen.getByText('GPT 主答 · Gemini、Claude 先独立核对')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('讨论轮数'))
    fireEvent.click(screen.getByText('各自答'))
    write('请比较结果')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(call.mock.calls[0][1].lead).toBeUndefined()
    expect(call.mock.calls[0][1].recipients).toEqual(['gpt', 'gemini', 'claude'])
    write('继续')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalledTimes(2))
    expect(call.mock.calls[1][1].recipients).toEqual(['gpt'])
  })
  it('原收件人已失效时不擅自把草稿转给别人', () => {
    localStorage.setItem('recipient-lab', 'unavailable')
    const { write, enter, call } = composer()
    write('继续')
    enter()
    expect(call).not.toHaveBeenCalled()
    expect(screen.getByText('本次发给')).toBeTruthy()
  })
  it('插入引用和附件都不改变笔记隐私', async () => {
    localStorage.setItem('local-draft-lab', '1')
    localStorage.setItem('draft-lab', '我的笔记')
    const { ctx, rendered, sent, input, call, enter } = composer({ file: 'data.md', tick: 1 })
    rendered.rerender(
      <Lab.Provider value={ctx}>
        <Composer sent={sent} preset={{ s: '#4 ', tick: 2 }} />
      </Lab.Provider>,
    )
    expect(input.value).toBe('我的笔记\n#4 ')
    expect(screen.getByLabelText('保存笔记')).toBeTruthy()
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(call.mock.calls[0][1]).toMatchObject({ note: true, recipients: [], files: [] })
  })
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
  it('切换收件人时一次性修改许可不转给另一位成员', async () => {
    const { write, enter, call, sent } = composer()
    fireEvent.click(screen.getByText('先审阅'))
    fireEvent.click(screen.getByRole('switch'))
    write('@Claude 改一下')
    enter()
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(call.mock.calls[0][1]).toMatchObject({ recipients: ['claude'], auto: false })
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
        ? [
            {
              id: 1,
              body: '很早的证据',
              sources: [7],
              category: 'evidence',
              active: 1,
              topic: 'lab',
            },
          ]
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
    localStorage.setItem(
      'file-lab-note.md',
      JSON.stringify({ base: 'previous', text: '恢复的版本' }),
    )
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

describe('重启后接着工作', () => {
  it('工作台只恢复现有课题与被动面板，终端不会自动启动', () => {
    const { ctx } = mockLab()
    const boot = { ...ctx.b, dataDir: 'profile', topics: [ctx.t] }
    saveDesk(boot, { topic: 'lab', panel: 'files', sidebar: false, width: 401 })
    expect(desk(boot)).toEqual({ topic: 'lab', panel: 'files', sidebar: false, width: 401 })
    expect(desk({ ...boot, topics: [] })).toBeUndefined()
    expect(desk({ ...boot, dataDir: 'other' })).toBeUndefined()
    saveDesk(boot, { topic: 'lab', panel: 'terminal', sidebar: true, width: 3000 })
    expect(desk(boot)).toMatchObject({ panel: null, width: 850 })
  })
  it('文件只从当前课题清单恢复，草稿和光标保留，磁盘变化后仍禁止覆盖', async () => {
    const { ctx, call } = mockLab()
    const spot = { path: 'draft.tex', head: 3, top: 45, left: 0 }
    saveFilePlace(ctx.b, 'lab', spot)
    expect(filePlace(ctx.b, 'lab', [])).toBeUndefined()
    expect(
      filePlace(ctx.b, 'lab', [{ path: 'draft.tex', size: 45, ts: 1, external: 'outside' }]),
    ).toBeUndefined()
    expect(filePlace(ctx.b, 'lab', [{ path: 'draft.tex', size: 5000000, ts: 1 }])).toBeUndefined()
    localStorage.setItem('file-lab-draft.tex', JSON.stringify({ text: '继续这一段', base: 'old' }))
    call
      .mockResolvedValueOnce([{ path: 'draft.tex', size: 44, ts: 1 }])
      .mockResolvedValueOnce({ text: '磁盘新版本', hash: 'new', versions: [] })
    render(
      <Lab.Provider value={ctx}>
        <Files dirty={vi.fn()} />
      </Lab.Provider>,
    )
    const el = (await screen.findByLabelText('编辑课题文件')) as HTMLTextAreaElement
    expect(el.value).toBe('继续这一段')
    expect(el.selectionStart).toBe(3)
    expect(el.scrollTop).toBe(45)
    expect(screen.getByRole('alert').textContent).toContain('阻止覆盖')
    expect(call).toHaveBeenCalledTimes(2)
  })
  it('恢复旧讨论所在的分页，不请求全部消息或发起新一轮', async () => {
    const { ctx, call } = mockLab()
    const msg = {
      topic: 'lab',
      kind: 'answer',
      id: 77,
      author: 'GPT',
      ts: 1,
      meta: {},
      body: '此处继续阅读',
    }
    const place = {
      anchor: 77,
      offset: -12,
      top: 20,
      last: 90,
      count: 40,
      historic: true,
      open: [],
    }
    saveChatPlace(ctx.b, 'lab', place)
    expect(chatPlace(ctx.b, 'other')).toBeUndefined()
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    vi.mocked(invoke)
      .mockClear()
      .mockResolvedValue({ messages: [msg, { ...msg, id: 90, body: '后续内容' }], more: true })
    try {
      render(
        <Lab.Provider value={ctx}>
          <Chat version={1} />
        </Lab.Provider>,
      )
      await screen.findByText('此处继续阅读')
      expect(invoke).toHaveBeenCalledWith('rpc', {
        method: 'messages',
        params: { topic: 'lab', timeline: true, before: 91, limit: 40 },
      })
      expect(document.querySelector('.timeline')?.scrollTop).toBeGreaterThan(0)
      expect(screen.getByText('回到最新')).toBeTruthy()
      expect(call).not.toHaveBeenCalled()
    } finally {
      vi.unstubAllGlobals()
    }
  })
  it('读到的消息已不可见时回到最新，绝不重播旧任务', async () => {
    const { ctx, call } = mockLab()
    saveChatPlace(ctx.b, 'lab', {
      anchor: 77,
      offset: -12,
      top: 20,
      last: 90,
      count: 39,
      historic: true,
      open: [],
    })
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    vi.mocked(invoke)
      .mockClear()
      .mockResolvedValueOnce({ messages: [], more: false })
      .mockResolvedValueOnce({
        messages: [
          { topic: 'lab', kind: 'answer', id: 111, author: 'GPT', ts: 1, meta: {}, body: '新讨论' },
        ],
        more: false,
      })
    try {
      render(
        <Lab.Provider value={ctx}>
          <Chat version={1} />
        </Lab.Provider>,
      )
      await screen.findByText('新讨论')
      expect(invoke).toHaveBeenCalledTimes(2)
      expect(chatPlace(ctx.b, 'lab')).toBeUndefined()
      expect(call).not.toHaveBeenCalled()
    } finally {
      vi.unstubAllGlobals()
    }
  })
  it('恢复草稿收件人和光标，不发送文本或重附文件', async () => {
    const first = composer({ file: 'note.md', tick: 1 })
    first.write('尚未发送的草稿')
    first.input.setSelectionRange(3, 3)
    fireEvent.select(first.input)
    first.rendered.unmount()
    const next = composer()
    expect(next.input.value).toBe('尚未发送的草稿')
    expect(next.input.selectionStart).toBe(3)
    expect(screen.queryByText('note.md')).toBeNull()
    expect(next.call).not.toHaveBeenCalled()
  })
})
