// @vitest-environment jsdom
import { afterEach, beforeEach, describe, it, vi, expect } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Lab, type Context } from '../src/api'
import MemoryDialog, { MemoryPanel } from '../src/Memory'
import Dialog from '../src/Dialog'
import { General } from '../src/Settings'
import { version } from '../package.json'

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal)
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true
    }
})
afterEach(() => cleanup())

const status = {
  version: 17,
  members: [
    { id: 'a', version: 15, stamp: 1800011111, memo: 1, held: false },
    { id: 'b', version: 17, stamp: 1800011111, memo: 1, held: true },
    { id: 'c', version: null, stamp: null, memo: 0, held: false },
  ],
}
function fixture(extra = {}) {
  const modal = vi.fn()
  const change = vi.fn(async (_name: string, _params?: unknown): Promise<unknown> => ({}))
  const call = vi.fn(async (name: string, _params?: unknown): Promise<unknown> =>
    name === 'memory.status'
      ? status
      : { body: '请核对标定条件', version: 3, scope: 'scope1', stamp: 0, ...extra },
  )
  const ctx = {
    modal,
    change,
    call,
    toast: vi.fn(),
    fail: vi.fn(),
    t: { id: 't', members: ['a', 'b', 'c'].map((id) => ({ id, name: '成员' + id, enabled: 1 })) },
    b: {
      topics: [],
      settings: { context: 10000, session: true, daily: 0, quotaLimit: 0, theme: 'auto' },
    },
  } as unknown as Context
  const click = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
  const mount = (child: React.ReactNode) => render(<Lab.Provider value={ctx}>{child}</Lab.Provider>)
  return { modal, call, change, click, mount }
}
describe('三层记忆', () => {
  it('只读版本列表，不预取或展示任何一位成员的备忘正文', async () => {
    const f = fixture()
    f.mount(<MemoryPanel version={1} />)
    await screen.findByText('1 位待补发')
    f.click(/研究记忆/)
    expect(screen.getByText('已递交至 v15')).toBeTruthy()
    expect(screen.getByText('已递交 v17')).toBeTruthy()
    expect(screen.getByText('暂缓备忘')).toBeTruthy()
    expect(screen.getByText('首次发言时载入')).toBeTruthy()
    expect(f.call).toHaveBeenCalledExactlyOnceWith('memory.status')
    expect(screen.queryByText('请核对标定条件')).toBeNull()
    f.click('成员a 的成员备忘')
    expect(f.modal).toHaveBeenCalledWith({ type: 'memory', target: 'a' })
  })
  it('单独存储成员备忘，保留版本和原始范围校验', async () => {
    const f = fixture()
    f.mount(<MemoryDialog member="a" />)
    const input = await screen.findByRole('textbox')
    fireEvent.change(input, { target: { value: '更换测量路径' } })
    f.click('保存')
    await waitFor(() => expect(f.modal).toHaveBeenCalledWith(null))
    expect(f.change).toHaveBeenCalledExactlyOnceWith('memory.memo.save', {
      body: '更换测量路径',
      scope: 'scope1',
      version: 3,
      member: 'a',
    })
  })
  it('分离课题时暂缓备忘，须人工重新确认', async () => {
    const f = fixture({ held: true })
    f.mount(<MemoryDialog member="b" />)
    await screen.findByText(/暂停发送/)
    expect(f.change).not.toHaveBeenCalled()
    expect(screen.queryByText(/公共假设/)).toBeNull()
    f.click('确认并启用')
    await waitFor(() =>
      expect(f.change).toHaveBeenCalledWith(
        'memory.memo.save',
        expect.objectContaining({ member: 'b', scope: 'scope1' }),
      ),
    )
  })
  it('个人说明默认不写入，清空时显式保存', async () => {
    const f = fixture()
    f.mount(<MemoryDialog />)
    const input = await screen.findByRole('textbox')
    expect(f.call).toHaveBeenCalledExactlyOnceWith('memory.profile', {})
    expect(screen.getByText(/所有课题/)).toBeTruthy()
    expect(f.change).not.toHaveBeenCalled()
    fireEvent.change(input, { target: { value: '' } })
    f.click('清空并保存')
    expect(f.change).toHaveBeenCalledExactlyOnceWith('memory.profile.save', { body: '', version: 3 })
  })
  it('起草公共假设不会直接写入现状或发送', async () => {
    const f = fixture()
    f.mount(<MemoryDialog member="a" />)
    await screen.findByRole('textbox')
    f.click(/起草公共假设/)
    expect(f.modal).toHaveBeenCalledWith({ type: 'card', category: 'hypothesis', body: '请核对标定条件' })
    expect(f.change).not.toHaveBeenCalled()
  })
  it('过期写入保留输入供核对，关闭会先提醒', async () => {
    const f = fixture()
    f.change.mockRejectedValueOnce(new Error('版本已经变化'))
    f.mount(<MemoryDialog member="a" />)
    const input = (await screen.findByRole('textbox')) as HTMLTextAreaElement
    fireEvent.change(input, { target: { value: '待验证的备忘' } })
    f.click('保存')
    await screen.findByText(/版本已经变化/)
    expect(input.value).toBe('待验证的备忘')
    f.click('取消')
    expect(f.modal).not.toHaveBeenCalled()
    f.click('放弃编辑')
    expect(f.modal).toHaveBeenCalledWith(null)
  })
  it('确认建议时能辨认备忘的真正所属成员和文本变化', async () => {
    const f = fixture()
    f.call.mockResolvedValueOnce({
      id: 'proposal',
      mid: 17,
      status: 'pending',
      before: '旧备忘',
      action: { member: 'b', op: 'memo', text: '新试验方法' },
    })
    f.mount(<Dialog value={{ type: 'review', key: 'proposal' }} />)
    await screen.findByText('更新成员备忘')
    expect(screen.getByText(/成员b/)).toBeTruthy()
    expect(document.querySelector('.diff')?.textContent).toContain('新试验方法')
    expect(f.change).not.toHaveBeenCalled()
  })
  it('可从工作台设置直接打开个人说明', () => {
    const f = fixture()
    f.mount(<General />)
    expect(screen.getByText('AILab3 · ' + version)).toBeTruthy()
    f.click(/个人说明/)
    expect(f.modal).toHaveBeenCalledWith({ type: 'memory' })
  })
})
