import { saveTree, treePlace } from './resume'
import { shortcut, windows } from './desktop'
import { useEffect, useLayoutEffect, useRef, useState, useMemo } from 'react'
import {
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  GitMerge,
  GripVertical,
  Import,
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
import { titles, useLab, type NodeInfo, type Panel } from './api'
import { IconButton, Mark } from './bits'
import './sidebar.css'

// Keep the menu outside the nested scroll area so the last topic is manageable
// even when its row is flush with the bottom edge of the list.
function TopicMenu({
  node,
  trigger,
  close,
}: {
  node: NodeInfo
  trigger: HTMLButtonElement
  close: () => void
}) {
  const { modal, change, fail } = useLab()
  const menu = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const box = menu.current!
    function position() {
      const r = trigger.getBoundingClientRect()
      const top =
        r.bottom + box.offsetHeight + 10 > window.innerHeight
          ? r.top - box.offsetHeight - 4
          : r.bottom + 4
      box.style.left = Math.max(6, r.right - box.offsetWidth) + 'px'
      box.style.top = Math.max(6, top) + 'px'
    }
    position()
    box.querySelector('button')?.focus({ preventScroll: true })
    window.addEventListener('resize', position)
    return () => window.removeEventListener('resize', position)
  }, [trigger])
  function dismiss() {
    close()
    trigger.focus({ preventScroll: true })
  }
  return (
    <>
      <div className="catch" onClick={dismiss} />
      <div
        ref={menu}
        className="menu topic-actions"
        role="group"
        aria-label={'课题操作 · ' + node.title}
        onBlur={(e) => {
          if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) close()
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault()
            dismiss()
          }
        }}
        onClick={close}
      >
        <button onClick={() => modal({ type: 'new', target: node.id })}>
          <Plus /> 新建子课题
        </button>
        <button onClick={() => modal({ type: 'edit', target: node.id })}>
          <Settings2 /> 编辑课题
        </button>
        <button onClick={() => modal({ type: 'link', source: node.id })}>
          <GitMerge /> 移动或合并到…
        </button>
        {node.parent && (
          <button
            onClick={() =>
              void change('link', { topic: node.id, relation: 'root', parent: null }).catch(fail)
            }
          >
            <Unlink2 /> 分离为独立课题
          </button>
        )}
      </div>
    </>
  )
}

export default function Sidebar() {
  const { b, t, go, panel, open, modal, change, toast, fail } = useLab()
  const [menu, show] = useState<{ id: string; trigger: HTMLButtonElement }>()
  const menuNode = menu && b.topics.find((n) => n.id === menu.id)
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
  const { children, busy, activity, path } = useMemo(() => {
    const children = new Map<string | null, NodeInfo[]>()
    const parents = new Map<string, string | null>()
    const busy = new Set(b.busy.map((job) => job.topic))
    for (const n of b.topics) {
      const list = children.get(n.parent) || []
      list.push(n)
      children.set(n.parent, list)
      parents.set(n.id, n.parent)
    }
    // Work and requests for review remain visible when an entire branch is closed.
    const activity = new Map<string, { running: boolean; pending: number }>()
    function count(n: NodeInfo) {
      const own = { running: busy.has(n.id), pending: n.pending || 0 }
      for (const child of children.get(n.id) || []) {
        const sub = count(child)
        own.running ||= sub.running
        own.pending += sub.pending
      }
      activity.set(n.id, own)
      return own
    }
    for (const n of children.get(null) || []) count(n)
    const parts = []
    for (let p = parents.get(t.id); p; p = parents.get(p)) parts.push(p)
    return { children, busy, activity, path: parts.join('/') }
  }, [t.id, b.topics, b.busy])
  const ancestors = path ? path.split('/') : []
  const reveal = useRef('')
  const current = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    show(undefined)
    reveal.current = t.id
    if (path)
      fold((old) => ({ ...old, ...Object.fromEntries(path.split('/').map((id) => [id, false])) }))
  }, [path, t.id])
  useLayoutEffect(() => {
    const row = current.current
    if (reveal.current !== t.id || !row) return
    row.scrollIntoView?.({ block: 'nearest' })
    reveal.current = ''
  }, [folded, t.id, path])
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
      if (!handle || e.target.closest('button:not(.topic-name):not([data-transfer]),.catch,.menu'))
        return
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
  function isCollapsed(id: string) {
    const kids = children.get(id)
    return !!kids && (folded[id] ?? kids.every((k) => k.relation === 'merge'))
  }
  const roots = children.get(null) ?? []
  const expanded = roots.some((n) => children.has(n.id) && !isCollapsed(n.id))
  function foldAll() {
    const next: Record<string, boolean> = {}
    for (const id of children.keys()) if (id) next[id] = expanded
    fold(next)
  }
  function item(n: NodeInfo, depth = 0): React.ReactNode {
    const kids = children.get(n.id)
    const collapsed = isCollapsed(n.id)
    const selected = n.id === t.id
    const contains = collapsed && ancestors.includes(n.id)
    const toggle = () => fold((old) => ({ ...old, [n.id]: !collapsed }))
    const { running, pending } = collapsed
      ? activity.get(n.id)!
      : { running: busy.has(n.id), pending: n.pending }
    return (
      <div key={n.id}>
        <div
          ref={selected ? current : undefined}
          className={
            'topic-row ' +
            (selected ? 'selected ' : contains ? 'contains-current ' : '') +
            (over === n.id ? 'drop ' : over === 'above:' + n.id ? 'insert ' : '')
          }
          data-transfer={JSON.stringify({ topic: n.id })}
          data-destination={n.id}
          data-parent={n.parent || ''}
          style={{ paddingLeft: 3 + Math.min(4, depth) * 12 }}
        >
          {kids ? (
            <button
              className="twisty"
              title={collapsed ? '展开' : '收起'}
              aria-label={(collapsed ? '展开 ' : '收起 ') + n.title}
              aria-expanded={!collapsed}
              onClick={toggle}
            >
              {collapsed ? <ChevronRight /> : <ChevronDown />}
            </button>
          ) : (
            <span className="topic-symbol" aria-hidden>
              {n.relation === 'merge' ? <GitMerge size={13} /> : depth > 0 && <i />}
            </span>
          )}
          <button
            className="topic-name"
            title={
              n.title +
              (n.relation === 'merge' ? ' · 已合并' : '') +
              (contains ? ' · 内含当前课题' : '')
            }
            aria-current={selected ? 'page' : undefined}
            onClick={() => go(n.id)}
            onKeyDown={(e) => {
              if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || !e.key.startsWith('Arrow'))
                return
              e.preventDefault()
              const left = e.key === 'ArrowLeft'
              const right = e.key === 'ArrowRight'
              if (kids && ((left && !collapsed) || (right && collapsed))) return toggle()
              const buttons = Array.from(
                container.current!.querySelectorAll<HTMLButtonElement>('.topic-name'),
              )
              if (left)
                buttons
                  .find(
                    (btn) =>
                      btn.closest<HTMLElement>('.topic-row')?.dataset.destination === n.parent,
                  )
                  ?.focus()
              else if (!right || kids)
                buttons[buttons.indexOf(e.currentTarget) + (e.key === 'ArrowUp' ? -1 : 1)]?.focus()
            }}
          >
            {n.title}
          </button>
          {running && (
            <i
              className="dot pulse"
              role="img"
              aria-label="工作中"
              title={collapsed ? '本组工作中' : '工作中'}
            />
          )}
          {pending > 0 && (
            <i
              className="dot pending"
              role="img"
              aria-label={pending + ' 项待审'}
              title={(collapsed ? '本组 ' : '') + pending + ' 项待审'}
            />
          )}
          <IconButton
            label={'管理 ' + n.title}
            className="overflow"
            aria-expanded={menu?.id === n.id}
            onClick={(e) => show({ id: n.id, trigger: e.currentTarget })}
          >
            <MoreHorizontal />
          </IconButton>
        </div>
        {!collapsed && kids?.map((k) => item(k, depth + 1))}
      </div>
    )
  }
  function toolButton(name: Panel, Icon: typeof Orbit, caption?: string) {
    const label = name === 'scope' && b.trajectory ? b.trajectory : titles[name]
    return (
      <button
        aria-label={label}
        title={name === 'terminal' ? label + ' ' + shortcut('J') : label}
        aria-pressed={panel === name}
        onClick={() => tool(name)}
      >
        <Icon size={17} />
        <span>{caption ?? label}</span>
      </button>
    )
  }
  return (
    <aside className="sidebar lab-nav" aria-label="课题与工具">
      {!windows && <div className="safe" data-tauri-drag-region />}
      <div className="brand" data-tauri-drag-region>
        <Mark width={28} />
        <b>AILab</b>
        {import.meta.env.VITE_AILAB_PREVIEW === '1' && (
          <small title="使用独立预览工作区，登录仍使用本机账号">预览版</small>
        )}
        <div className="fill" data-tauri-drag-region />
        <IconButton label={'新建课题 ' + shortcut('N')} onClick={() => modal({ type: 'new' })}>
          <Plus />
        </IconButton>
      </div>
      <button
        className="searchbox"
        aria-label="搜索课题与对话"
        title="搜索课题与对话"
        aria-pressed={panel === 'search'}
        onClick={() => tool('search')}
      >
        <Search size={15} />
        <span>搜索课题与对话</span>
        <span className="fill" />
        <kbd>{shortcut('K')}</kbd>
      </button>
      <div className="section-label">
        课题
        {b.busy.length > 0 && <span className="topic-activity">{b.busy.length} 个工作中</span>}
        <div className="fill" />
        {children.size > 1 && (
          <IconButton label={expanded ? '收起全部子课题' : '展开全部子课题'} onClick={foldAll}>
            {expanded ? <ChevronsDownUp /> : <ChevronsUpDown />}
          </IconButton>
        )}
        <IconButton label="导入课题" onClick={() => modal({ type: 'import' })}>
          <Import />
        </IconButton>
      </div>
      <div
        className="tree"
        ref={container}
        onScroll={(e) => saveTree(b, folded, e.currentTarget.scrollTop)}
      >
        {roots.map((n) => item(n))}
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
      <nav
        className={'desk-shortcuts' + (b.trajectory ? ' has-viewer' : '')}
        aria-label="工作台工具"
      >
        {b.trajectory && toolButton('scope', Orbit)}
        {toolButton('terminal', SquareTerminal)}
        {toolButton('plugins', Puzzle)}
        {toolButton('usage', Gauge, '用量')}
        {toolButton('settings', Settings2, '设置')}
      </nav>
      {menu && menuNode && (
        <TopicMenu node={menuNode} trigger={menu.trigger} close={() => show(undefined)} />
      )}
    </aside>
  )
}
