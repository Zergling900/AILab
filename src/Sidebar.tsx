import { saveTree, treePlace } from './resume'
import { shortcut, windows } from './desktop'
import { useEffect, useRef, useState, useMemo } from 'react'
import {
  ChevronDown,
  ChevronRight,
  CircleDot,
  FolderClosed,
  GitMerge,
  GripVertical,
  Import,
  MessageSquare,
  MoreHorizontal,
  Orbit,
  Plus,
  Puzzle,
  Search,
  Settings2,
  SquareTerminal,
  Gauge,
  Unlink2,
} from 'lucide-react'
import { useLab, type NodeInfo, type Panel } from './api'
import { IconButton, Mark } from './bits'

export default function Sidebar() {
  const { b, t, go, panel, open, modal, change, toast, fail } = useLab()
  const [menu, show] = useState('')
  const [tree] = useState(() => treePlace(b))
  const [folded, fold] = useState<Record<string, boolean>>(tree.folded)
  const container = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (container.current) container.current.scrollTop = tree.top
  }, [])
  useEffect(() => {
    saveTree(b, folded, container.current?.scrollTop ?? 0)
  }, [folded])
  const [over, setOver] = useState('')
  const [dragging, drag] = useState('')
  const tool = (name: Panel) => open(panel === name ? null : name)
  const children = useMemo(() => {
    const groups = new Map<string | null, NodeInfo[]>()
    for (const n of b.topics) {
      const list = groups.get(n.parent) || []
      list.push(n)
      groups.set(n.parent, list)
    }
    return groups
  }, [b.topics])
  const path = useMemo(() => {
    const parents = new Map(b.topics.map((n) => [n.id, n.parent]))
    const parts = []
    for (let p = parents.get(t.id); p; p = parents.get(p)) parts.push(p)
    return parts.join('/')
  }, [t.id, b.topics])
  useEffect(() => {
    if (path)
      fold((old) => ({ ...old, ...Object.fromEntries(path.split('/').map((id) => [id, false])) }))
  }, [path, t.id])
  type Move = { topic: string; ids?: number[] }
  const delivery = useRef<(v: Move, action: string, id?: string) => void>(() => {})
  delivery.current = (v, action, id) => {
    if (v.ids) {
      if (id && id !== v.topic)
        void change('reference', { topic: v.topic, target: id, ids: v.ids })
          .then(() => toast('已引用到目标课题，原文保留。'))
          .catch(fail)
      else if (!id) modal({ type: 'split', source: v.topic, ids: v.ids })
      return
    }
    if (v.topic === id) return
    if (id && action.startsWith('above:')) {
      void change('reorder', { topic: v.topic, target: id }).catch(fail)
      return
    }
    if (!id) {
      if (b.topics.find((x) => x.id === v.topic)?.parent)
        void change('link', { topic: v.topic, relation: 'root', parent: null })
          .then(() => toast('已分离为独立课题。'))
          .catch(fail)
      return
    }
    modal({ type: 'link', source: v.topic, target: id })
  }
  // WebKit's HTML drag data store can be consumed by a native window before drop.
  // Use pointer coordinates and the current topic tree, never serialized outside input.
  useEffect(() => {
    type Active = {
      from: Move
      pointer: number
      x: number
      y: number
      moving: boolean
      hint: HTMLElement
    }
    let active: Active | undefined
    let suppress = false
    function begin(e: PointerEvent) {
      if (e.button !== 0 || !e.isPrimary || !(e.target instanceof Element)) return
      const handle = e.target.closest<HTMLElement>('[data-transfer]')
      if (!handle || e.target.closest('button:not(.topic-name),.catch,.menu')) return
      const v = JSON.parse(handle.dataset.transfer!) as Move
      const hint = document.createElement('div')
      hint.className = 'moving-item'
      hint.textContent = v.ids
        ? v.ids.length + ' 条发言'
        : handle.querySelector('.topic-name')?.textContent || '课题'
      active = { from: v, pointer: e.pointerId, x: e.clientX, y: e.clientY, moving: false, hint }
    }
    function move(e: PointerEvent) {
      if (!active || active.pointer !== e.pointerId) return ''
      const a = active
      if (!a.moving) {
        if (Math.hypot(e.clientX - a.x, e.clientY - a.y) < 5) return ''
        a.moving = true
        document.body.appendChild(a.hint)
        document.body.classList.add('drag-active')
        drag(a.from.ids ? 'message' : a.from.topic)
      }
      e.preventDefault()
      a.hint.style.transform = 'translate(' + (e.clientX + 12) + 'px,' + (e.clientY + 9) + 'px)'
      const el = document
        .elementFromPoint(e.clientX, e.clientY)
        ?.closest<HTMLElement>('[data-destination]')
      const id = el?.dataset.destination
      let zone = ''
      if (id && el && id !== a.from.topic) {
        zone = id
        const src = document.querySelector<HTMLElement>('[data-destination="' + a.from.topic + '"]')
        if (
          !a.from.ids &&
          id !== 'root' &&
          e.clientY - el.getBoundingClientRect().top < 7 &&
          src?.dataset.parent === el.dataset.parent
        )
          zone = 'above:' + id
        const tree = el.closest<HTMLElement>('.tree')
        if (tree) {
          const rect = tree.getBoundingClientRect()
          if (e.clientY - rect.top < 24) tree.scrollTop -= 13
          if (rect.bottom - e.clientY < 24) tree.scrollTop += 13
        }
      }
      setOver(zone)
      return zone
    }
    function cancel() {
      if (active?.moving) {
        active.hint.remove()
        document.body.classList.remove('drag-active')
        setOver('')
        drag('')
      }
      active = undefined
    }
    function finish(e: PointerEvent) {
      if (!active || e.pointerId !== active.pointer) return
      const v = active.from
      const dst = move(e)
      if (active.moving) {
        suppress = true
        setTimeout(() => {
          suppress = false
        }, 0)
      }
      cancel()
      if (dst) delivery.current(v, dst, dst === 'root' ? undefined : dst.replace(/^above:/, ''))
    }
    function block(e: MouseEvent) {
      if (suppress) {
        e.preventDefault()
        e.stopImmediatePropagation()
      }
    }
    function keys(e: KeyboardEvent) {
      if (e.key === 'Escape' && active?.moving) {
        e.preventDefault()
        cancel()
      }
    }
    document.addEventListener('pointerdown', begin, true)
    document.addEventListener('pointermove', move, true)
    document.addEventListener('pointerup', finish, true)
    document.addEventListener('pointercancel', cancel, true)
    document.addEventListener('keydown', keys, true)
    document.addEventListener('click', block, true)
    window.addEventListener('blur', cancel)
    return () => {
      cancel()
      document.removeEventListener('pointerdown', begin, true)
      document.removeEventListener('pointermove', move, true)
      document.removeEventListener('pointerup', finish, true)
      document.removeEventListener('pointercancel', cancel, true)
      document.removeEventListener('keydown', keys, true)
      document.removeEventListener('click', block, true)
      window.removeEventListener('blur', cancel)
    }
  }, [])
  function item(n: NodeInfo, depth = 0): React.ReactNode {
    const kids = children.get(n.id) || []
    const collapsed = folded[n.id] ?? (kids.length > 0 && kids.every((k) => k.relation === 'merge'))
    const Icon =
      n.relation === 'merge'
        ? GitMerge
        : kids.length
          ? FolderClosed
          : n.relation === 'branch'
            ? CircleDot
            : MessageSquare
    return (
      <div key={n.id}>
        <div
          className={
            'topic-row ' +
            (n.id === t.id ? 'selected ' : '') +
            (over === n.id ? 'drop ' : over === 'above:' + n.id ? 'insert ' : '')
          }
          data-transfer={JSON.stringify({ topic: n.id })}
          data-destination={n.id}
          data-parent={n.parent || ''}
          style={{ paddingLeft: 10 + Math.min(5, depth) * 13 }}
        >
          {kids.length > 0 ? (
            <button
              className="twisty"
              title={collapsed ? '展开' : '收起'}
              onClick={() => fold((old) => ({ ...old, [n.id]: !collapsed }))}
            >
              {collapsed ? <ChevronRight /> : <ChevronDown />}
            </button>
          ) : (
            <Icon size={15} />
          )}
          <button
            className="topic-name"
            title={n.title + (n.relation === 'merge' ? ' · 已合并' : '')}
            onClick={() => go(n.id)}
          >
            {n.title}
          </button>
          {b.busy.some((j) => j.topic === n.id) ? (
            <i className="dot pulse" />
          ) : n.pending > 0 ? (
            <i className="dot pending" />
          ) : null}
          <IconButton
            label={'管理 ' + n.title}
            className="overflow"
            onClick={() => show(menu === n.id ? '' : n.id)}
          >
            <MoreHorizontal />
          </IconButton>
          {menu === n.id && (
            <>
              <div className="catch" onClick={() => show('')} />
              <div className="menu fly" onClick={() => show('')}>
                <button onClick={() => modal({ type: 'new', target: n.id })}>
                  <Plus />
                  新建子课题
                </button>
                <button onClick={() => modal({ type: 'edit', target: n.id })}>
                  <Settings2 />
                  编辑课题
                </button>
                <button onClick={() => modal({ type: 'link', source: n.id })}>
                  <GitMerge />
                  移动或合并到…
                </button>
                {n.parent && (
                  <button
                    onClick={() =>
                      void change('link', { topic: n.id, relation: 'root', parent: null }).catch(
                        fail,
                      )
                    }
                  >
                    <Unlink2 />
                    分离为独立课题
                  </button>
                )}
              </div>
            </>
          )}
        </div>
        {!collapsed && kids.map((k) => item(k, depth + 1))}
      </div>
    )
  }
  return (
    <aside className="sidebar">
      {!windows && <div className="safe" data-tauri-drag-region />}
      <div className="brand" data-tauri-drag-region>
        <Mark width={33} />
        <b>AILab</b>
        {import.meta.env.VITE_AILAB_PREVIEW === '1' && (
          <small title="使用独立预览工作区，登录仍使用本机账号">预览版</small>
        )}
        <div className="fill" data-tauri-drag-region />
        <IconButton label={'新建课题 ' + shortcut('N')} onClick={() => modal({ type: 'new' })}>
          <Plus />
        </IconButton>
      </div>
      <button className="searchbox" onClick={() => tool('search')}>
        <Search size={15} />
        搜索
        <span className="fill" />
        <kbd>{shortcut('K')}</kbd>
      </button>
      <div className="section-label">
        课题
        <div className="fill" />
        <IconButton label="导入课题" onClick={() => modal({ type: 'import' })}>
          <Import />
        </IconButton>
      </div>
      <div
        className="tree"
        ref={container}
        onScroll={(e) => saveTree(b, folded, e.currentTarget.scrollTop)}
      >
        {(children.get(null) || []).map((n) => item(n))}
        <div
          className={
            'root-drop ' +
            (dragging || over === 'root' ? 'visible ' : '') +
            (over === 'root' ? 'drop' : '')
          }
          data-destination="root"
        >
          <GripVertical />
          {dragging && dragging !== 'message' ? '移到顶层' : '拖来消息拆分课题'}
        </div>
      </div>
      <nav className="tools">
        {b.trajectory && (
          <button className={panel === 'scope' ? 'active' : ''} onClick={() => tool('scope')}>
            <Orbit />
            {b.trajectory}
          </button>
        )}
        <button className={panel === 'terminal' ? 'active' : ''} onClick={() => tool('terminal')}>
          <SquareTerminal />
          终端
          <span className="fill" />
          <kbd>{shortcut('J')}</kbd>
        </button>
        <button className={panel === 'plugins' ? 'active' : ''} onClick={() => tool('plugins')}>
          <Puzzle />
          扩展
        </button>
      </nav>
      <footer>
        <button onClick={() => tool('usage')}>
          <Gauge />
          {b.busy.length ? b.busy.length + ' 个课题工作中' : '用量与额度'}
        </button>
        <div className="fill" />
        <IconButton
          label="工作台设置"
          onClick={() => tool('settings')}
          active={panel === 'settings'}
        >
          <Settings2 />
        </IconButton>
      </footer>
    </aside>
  )
}
