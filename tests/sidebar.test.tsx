// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import Sidebar from '../src/Sidebar'
import { Lab, type Context, type NodeInfo } from '../src/api'
import { saveTree, treePlace } from '../src/resume'

function setup() {
  const topics = [
    ['lab', '主课题', null, 'root', 0],
    ['first', '第一章', 'lab', 'branch', 0],
    ['second', '第二章', 'first', 'branch', 2],
    ['notes', '原始记录', 'first', 'merge', 0],
    ['other', '另一课题', null, 'root', 0],
  ].map(([id, title, parent, relation, pending]) => ({
    id,
    title,
    parent,
    relation,
    pending,
  })) as NodeInfo[]
  const go = vi.fn(),
    open = vi.fn(),
    modal = vi.fn(),
    change = vi.fn(async () => null)
  const ctx = {
    b: { topics, dataDir: 'offline', busy: [{ topic: 'notes' }], trajectory: 'Viewer' },
    t: topics[0],
    panel: null,
    open,
    go,
    modal,
    change,
    toast: vi.fn(),
    fail: vi.fn(),
  } as unknown as Context
  const sidebar = (next: Partial<Context> = {}) => (
    <Lab.Provider value={{ ...ctx, ...next }}>
      <Sidebar />
    </Lab.Provider>
  )
  return { ctx, open, go, modal, change, sidebar }
}

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.restoreAllMocks()
})

describe('课题侧栏', () => {
  it('可收起所有分支，折叠后仍标出运行中和待审的子课题', () => {
    const { ctx, sidebar } = setup()
    render(sidebar())
    const primary = screen.getByText('主课题')
    expect(primary.getAttribute('aria-current')).toBe('page')
    expect(screen.getByText('第二章')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('收起全部子课题'))
    expect(screen.queryByText('第一章')).toBeNull()
    expect(treePlace(ctx.b).folded).toMatchObject({ lab: true, first: true })
    const parent = primary.closest('.topic-row')!
    expect(parent.querySelector('.pending')?.getAttribute('title')).toContain('2 项待审')
    expect(parent.querySelector('.pulse')?.getAttribute('title')).toContain('工作中')
    fireEvent.click(screen.getByLabelText('展开全部子课题'))
    expect(screen.getByText('原始记录')).toBeTruthy()
    expect(parent.querySelector('.pending')).toBeNull()
    expect(parent.querySelector('.pulse')).toBeNull()
  })

  it('切换至已折叠的分支时，只展开该分支所在路径', () => {
    const { ctx, sidebar } = setup()
    saveTree(ctx.b, { lab: true, first: true }, 0)
    const view = render(sidebar())
    expect(screen.queryByText('第二章')).toBeNull()
    view.rerender(sidebar({ t: { ...ctx.t, id: 'first' } }))
    expect(screen.getByText('第一章').getAttribute('aria-current')).toBe('page')
    expect(screen.queryByText('第二章')).toBeNull()
    view.rerender(sidebar({ t: { ...ctx.t, id: 'second' } }))
    expect(screen.getByText('第二章').getAttribute('aria-current')).toBe('page')
    expect(treePlace(ctx.b).folded).toMatchObject({ lab: false, first: false })
  })

  it('键盘可以浏览课题、收展分支、退出操作菜单，移动焦点本身不会切换课题', () => {
    const { go, modal, sidebar } = setup()
    render(sidebar())
    const first = screen.getByText('第一章')
    fireEvent.keyDown(screen.getByText('主课题'), { key: 'ArrowDown' })
    expect(document.activeElement).toBe(first)
    fireEvent.keyDown(first, { key: 'ArrowLeft' })
    expect(screen.queryByText('第二章')).toBeNull()
    fireEvent.keyDown(first, { key: 'ArrowRight' })
    expect(screen.getByText('第二章')).toBeTruthy()
    const manage = screen.getByLabelText('管理 第一章')
    fireEvent.click(manage)
    expect(document.activeElement).toBe(screen.getByText('新建子课题'))
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(screen.queryByText('新建子课题')).toBeNull()
    expect(document.activeElement).toBe(manage)
    expect(go).not.toHaveBeenCalled()
    fireEvent.click(manage)
    fireEvent.click(screen.getByText('移动或合并到…'))
    expect(modal).toHaveBeenCalledExactlyOnceWith({ type: 'link', source: 'first' })
  })

  it('所有工具可从左栏直接打开，未配置的外部查看器没有入口', () => {
    const { ctx, sidebar, open, modal } = setup()
    const view = render(sidebar())
    for (const [name, panel] of [
      ['搜索课题与对话', 'search'],
      ['终端', 'terminal'],
      ['Viewer', 'scope'],
      ['扩展', 'plugins'],
      ['用量与额度', 'usage'],
      ['工作台设置', 'settings'],
    ]) {
      fireEvent.click(screen.getByRole('button', { name }))
      expect(open).toHaveBeenLastCalledWith(panel)
    }
    fireEvent.click(screen.getByLabelText('导入课题'))
    expect(modal).toHaveBeenLastCalledWith({ type: 'import' })
    view.rerender(sidebar({ b: { ...ctx.b, trajectory: null }, panel: 'settings' }))
    expect(screen.queryByText('Viewer')).toBeNull()
    fireEvent.click(screen.getByLabelText('工作台设置'))
    expect(open).toHaveBeenLastCalledWith(null)
  })

  it('保留课题排序、合并、分离，以及从消息按钮引用和拆分的拖动目标', () => {
    const { sidebar, modal, change } = setup()
    render(
      <>
        {sidebar()}
        <button data-transfer={JSON.stringify({ topic: 'lab', ids: [7, 9] })}>选中的发言</button>
      </>,
    )
    const prior = document.elementFromPoint
    function drag(name: string, to: HTMLElement, y = 18) {
      const from = screen.getByText(name)
      document.elementFromPoint = () => to
      const pointer = { pointerId: 1, isPrimary: true, button: 0 }
      fireEvent.pointerDown(from, { ...pointer, clientX: 280, clientY: 40 })
      fireEvent.pointerMove(document, { ...pointer, clientX: 46, clientY: y })
      expect(document.body.classList.contains('drag-active')).toBe(true)
      fireEvent.pointerUp(document, { ...pointer, clientX: 46, clientY: y })
      expect(document.body.classList.contains('drag-active')).toBe(false)
    }
    try {
      const root = document.querySelector<HTMLElement>('[data-destination="root"]')!
      const other = screen.getByText('另一课题')
      drag('主课题', other, 4)
      expect(change).toHaveBeenLastCalledWith('reorder', { topic: 'lab', target: 'other' })
      drag('主课题', other)
      expect(modal).toHaveBeenLastCalledWith({ type: 'link', source: 'lab', target: 'other' })
      drag('第一章', root)
      expect(change).toHaveBeenLastCalledWith('link', {
        topic: 'first',
        relation: 'root',
        parent: null,
      })
      drag('选中的发言', other)
      expect(change).toHaveBeenLastCalledWith('reference', {
        topic: 'lab',
        target: 'other',
        ids: [7, 9],
      })
      drag('选中的发言', root)
      expect(modal).toHaveBeenLastCalledWith({ type: 'split', source: 'lab', ids: [7, 9] })
    } finally {
      document.elementFromPoint = prior
    }
  })
})
