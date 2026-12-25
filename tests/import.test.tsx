// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, vi, expect } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Lab, type Context } from '../src/api'
import ImportDialog from '../src/ImportDialog'
import { open } from '@tauri-apps/plugin-dialog'

vi.mock('@tauri-apps/plugin-dialog', () => ({ open: vi.fn() }))

const sample = {
  token: 'preview-1',
  kind: 'content',
  title: '预览标题',
  sources: [
    {
      name: '资料',
      format: '对话',
      records: 2,
      chars: 14,
      sample: [
        { index: 0, author: '我', body: '建模时应当如何选取？' },
        { index: 1, author: 'Claude', body: '请先做一个对照。' },
      ],
    },
  ],
}
function setup() {
  const call = vi.fn(async (_method: string, _params?: any): Promise<any> => sample)
  const change = vi.fn(async (_method: string, _params?: any): Promise<any> => ({ id: 'added' }))
  const go = vi.fn()
  const modal = vi.fn()
  const toast = vi.fn()
  const ctx = { call, change, go, modal, toast } as unknown as Context
  const view = render(
    <Lab.Provider value={ctx}>
      <ImportDialog />
    </Lab.Provider>,
  )
  const paste = (value: string) =>
    fireEvent.change(screen.getByRole('textbox', { name: '对话、分享链接或研究笔记' }), {
      target: { value },
    })
  const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
  return { call, change, modal, go, toast, paste, click, view }
}
beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal)
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
})
afterEach(() => {
  cleanup()
  vi.resetAllMocks()
})

describe('导入课题', () => {
  it('只在手动预览后提供确认，改名并跳到新课题', async () => {
    const { call, change, click, paste, go } = setup()
    paste('原文')
    expect(call).not.toHaveBeenCalled()
    click('预览')
    const input = await screen.findByLabelText('课题名称')
    expect(call).toHaveBeenCalledWith('import.preview', { text: '原文' })
    expect(change).not.toHaveBeenCalled()
    expect(screen.getByText('请先做一个对照。')).toBeTruthy()
    fireEvent.change(input, { target: { value: ' 新标题 ' } })
    click('导入课题')
    await waitFor(() => expect(go).toHaveBeenCalledWith('added'))
    expect(change).toHaveBeenCalledExactlyOnceWith('import.commit', {
      token: sample.token,
      title: '新标题',
    })
  })
  it('链接读取失败后可补正文且不丢出处', async () => {
    const { call, change, click, paste } = setup()
    const url = 'https://chatgpt.com/c/not-public'
    call.mockRejectedValueOnce(new Error('页面需要登录'))
    paste(url)
    expect(call).not.toHaveBeenCalled()
    click('读取分享页')
    expect((await screen.findByRole('alert')).textContent).toContain('需要登录')
    expect(screen.getByText(url)).toBeTruthy()
    paste('我：问题\nAI：答复')
    click('预览')
    await screen.findByLabelText('课题名称')
    expect(call).toHaveBeenNthCalledWith(2, 'import.preview', { url, text: '我：问题\nAI：答复' })
    expect(change).not.toHaveBeenCalled()
    click('返回')
    expect(call).toHaveBeenCalledWith('import.cancel', { token: sample.token })
    expect(screen.getByDisplayValue(/问题/)).toBeTruthy()
  })
  it('本机 Codex 链接只在点击预览时才读取', async () => {
    const { call, click, paste } = setup()
    const thread = 'codex://threads/018bcfe5-6800-7123-8012-12345678abcd'
    paste(thread)
    expect(call).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: '读取分享页' })).toBeNull()
    click('预览')
    await screen.findByLabelText('课题名称')
    expect(call).toHaveBeenCalledExactlyOnceWith('import.preview', { thread })
  })
  it('仅保存链接是单独的显式操作，不会触发远程请求', async () => {
    const { call, change, click, paste, view } = setup()
    const url = 'https://claude.ai/chat/private'
    paste(url)
    click('仅保存链接')
    await screen.findByLabelText('课题名称')
    expect(call).toHaveBeenCalledExactlyOnceWith('import.preview', { url, reference: true })
    view.unmount()
    expect(call).toHaveBeenCalledWith('import.cancel', { token: sample.token })
    expect(change).not.toHaveBeenCalled()
  })
  it('对话导出支持筛选和单选，只提交选择的预览', async () => {
    const { call, change, click } = setup()
    vi.mocked(open).mockResolvedValueOnce(['/example.zip'] as never)
    call.mockResolvedValueOnce({
      kind: 'conversations',
      digest: 'hash',
      name: 'example.zip',
      options: Array.from({ length: 12 }, (_, i) => ({ key: String(i), title: '对话 ' + i, count: 5 })),
    })
    click('选择文件')
    fireEvent.change(await screen.findByLabelText('筛选标题'), { target: { value: '对话 11' } })
    expect(screen.getAllByRole('radio')).toHaveLength(1)
    expect((screen.getByRole('button', { name: '预览' }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('radio'))
    click('预览')
    await screen.findByLabelText('课题名称')
    expect(call).toHaveBeenLastCalledWith('import.preview', {
      paths: ['/example.zip'],
      choice: '11',
      digest: 'hash',
    })
    expect(change).not.toHaveBeenCalled()
    click('返回')
    expect((screen.getByRole('radio', { name: /对话 11/ }) as HTMLInputElement).checked).toBe(true)
  })
  it('普通文件夹只读取勾选的文件，重复资料打开原课题', async () => {
    const { call, change, click, go } = setup()
    vi.mocked(open).mockResolvedValueOnce('/Research')
    call
      .mockResolvedValueOnce({
        kind: 'files',
        name: 'Research',
        options: ['a.md', 'b.md'].map((x) => ({ title: x, key: x })),
      })
      .mockResolvedValueOnce({ ...sample, existing: 'old' })
    click(/选择文件夹/)
    fireEvent.click(await screen.findByLabelText('a.md'))
    click('预览')
    await screen.findByRole('button', { name: '打开已有课题' })
    expect(call).toHaveBeenLastCalledWith('import.preview', { paths: ['/Research'], files: ['a.md'] })
    click('打开已有课题')
    expect(go).toHaveBeenCalledWith('old')
    expect(change).not.toHaveBeenCalled()
  })
  it('旧课题继续预览子课题、记录和任务，提交失败保留窗口', async () => {
    const { call, change, modal, click } = setup()
    vi.mocked(open).mockResolvedValueOnce('/Old')
    call.mockResolvedValueOnce({
      kind: 'legacy',
      title: '目录',
      token: 'old',
      topics: [
        { title: '主课题', records: 400, bytes: 2048 },
        { title: '子课题', records: 12, bytes: 80 },
      ],
    })
    change.mockRejectedValueOnce(new Error('请重新预览'))
    click(/选择文件夹/)
    expect(await screen.findByText('↳ 子课题')).toBeTruthy()
    expect(screen.getByText(/400 条记录/)).toBeTruthy()
    click('导入课题')
    expect((await screen.findByRole('alert')).textContent).toContain('请重新预览')
    expect(modal).not.toHaveBeenCalled()
  })
})
