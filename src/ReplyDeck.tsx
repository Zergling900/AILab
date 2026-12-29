import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { CheckCheck, CircleAlert, Minus, TriangleAlert } from 'lucide-react'
import { listenEngine, useLab, type Job } from './api'
import { Badge } from './bits'
import { MessageBody, MessageView, type MessageActions } from './MessageView'
import { orderedReplies, defaultReply, type Reply, type Turn } from './turns'

type Props = {
  turn: Turn
  actions: MessageActions
  job?: Job
  picked?: number
  choose: (id?: number) => void
}

function status(r: Reply, pending: boolean) {
  if (!r.row) return '正在回复'
  if (r.row.kind === 'error') return '未能回复'
  if (r.row.kind === 'skip') return '跳过'
  if (pending) return '有待审修改'
  if (r.row.meta.warnings?.length) return '有提示'
  return ''
}

function handlesHorizontalScroll(node: EventTarget | null, area: HTMLElement) {
  if (!(node instanceof Element)) return false
  if (node.closest('button, a, select, input, textarea, [data-transfer]')) return true
  // Keep horizontal scrolling available to wide equations, tables and code.
  for (let p: Element | null = node; p && p !== area; p = p.parentElement)
    if (
      p.scrollWidth > p.clientWidth + 1 &&
      ['auto', 'scroll'].includes(getComputedStyle(p).overflowX)
    )
      return true
  return false
}

function useSlide(canSwitch: boolean, step: (direction: number) => void) {
  const ref = useRef<HTMLDivElement>(null)
  const start = useRef<{ x: number; y: number } | null>(null)
  const go = useRef(step)
  useLayoutEffect(() => {
    go.current = step
  }, [step])
  useEffect(() => {
    const host = ref.current
    if (!host || !canSwitch) return
    let distance = 0,
      last = 0,
      fired = false
    const wheel = (e: WheelEvent) => {
      if (
        e.ctrlKey ||
        e.metaKey ||
        e.shiftKey ||
        Math.abs(e.deltaX) < Math.max(1, Math.abs(e.deltaY) * 1.6)
      )
        return
      if (handlesHorizontalScroll(e.target, host)) return
      if (e.cancelable) e.preventDefault()
      // Trackpad inertia should only advance by one member per gesture.
      if (e.timeStamp - last > 220) {
        distance = 0
        fired = false
      }
      last = e.timeStamp
      if (fired) return
      distance += e.deltaX * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? host.clientWidth : 1)
      if (Math.abs(distance) >= 58) {
        fired = true
        go.current(Math.sign(distance))
      }
    }
    host.addEventListener('wheel', wheel, { passive: false })
    return () => host.removeEventListener('wheel', wheel)
  }, [canSwitch])
  return {
    ref,
    onTouchStart(e: React.TouchEvent<HTMLDivElement>) {
      const touch = e.touches[0]
      start.current =
        canSwitch && e.touches.length === 1 && !handlesHorizontalScroll(e.target, e.currentTarget)
          ? { x: touch.clientX, y: touch.clientY }
          : null
    },
    onTouchCancel() {
      start.current = null
    },
    onTouchEnd(e: React.TouchEvent<HTMLDivElement>) {
      const origin = start.current,
        point = e.changedTouches[0]
      start.current = null
      if (!origin || !point || window.getSelection()?.toString()) return
      const dx = origin.x - point.clientX
      if (Math.abs(dx) > Math.max(50, Math.abs(origin.y - point.clientY) * 1.6))
        go.current(Math.sign(dx))
    },
  }
}

// Only the active reply is mounted. Incoming drafts update this subtree rather
// than parsing and laying out every other member's Markdown.
export default function ReplyDeck({ turn, job, actions, picked, choose }: Props) {
  const { t } = useLab()
  const uid = useId()
  const [parts, update] = useState(job?.live || {})
  const [draft, setDraft] = useState<{ author: string; round: number }>()
  const motion = useRef<{ start: number; dir: number; focus?: string } | null>(null)
  useEffect(() => {
    if (job) update(job.live)
  }, [job?.live])
  useEffect(() => {
    if (!job) return
    let active = true
    const release = listenEngine(({ event, payload: p }) => {
      if (
        active &&
        event === 'draft' &&
        p.topic === job.topic &&
        p.batch === job.batch &&
        p.round === job.round
      )
        update((old) => ({ ...old, [p.member]: p.text }))
    })
    return () => {
      active = false
      void release.then((f) => f())
    }
  }, [job?.topic, job?.batch, job?.round, job?.phase])
  const waiting: Reply[] = job
    ? job.names.flatMap((author) => {
        const member = t.members.find((m) => m.name === author)?.id
        if (
          turn.rows.some(
            (r) =>
              r.meta.round === job.round &&
              (r.author === author || (member && r.meta.member === member)),
          )
        )
          return []
        return [{ author, member, round: job.round, lead: job.phase === 'lead' }]
      })
    : []
  const replies = orderedReplies(turn, waiting)
  const active =
    replies.find((r) => r.row && r.row.id === picked) ||
    (draft && replies.find((r) => r.author === draft.author && r.round === draft.round)) ||
    defaultReply(replies)
  // An explicitly selected live draft becomes a stable, local bookmark once
  // the engine publishes its message ID. Unselected drafts never override the lead.
  useLayoutEffect(() => {
    if (!draft) return
    if (picked) setDraft(undefined)
    else if (active?.row && active.author === draft.author && active.round === draft.round) {
      choose(active.row.id)
      setDraft(undefined)
    }
  }, [draft, active?.row?.id, picked])
  const rounds = [...new Set(replies.map((r) => r.round))]
  const members = replies.filter((r) => r.round === active?.round)
  const index = members.indexOf(active)
  const multi = members.length > 1
  const pending = (r: Reply) =>
    t.approvals.some((a) => a.mid === r.row?.id && a.status === 'pending')
  const shift = (next: Reply | undefined, focus?: string) => {
    const root = slide.ref.current
    if (!next || next === active || !root) return
    motion.current = {
      start: root.getBoundingClientRect().top,
      dir: replies.indexOf(next) > replies.indexOf(active) ? 1 : -1,
      focus,
    }
    setDraft(next.row ? undefined : { author: next.author, round: next.round })
    choose(next.row?.id)
  }
  const slide = useSlide(multi, (dir) => shift(members[index + dir]))
  useLayoutEffect(() => {
    const host = slide.ref.current,
      swap = motion.current
    if (!swap || !host) return
    motion.current = null
    const box = host.closest<HTMLElement>('.timeline')
    if (box) {
      // When the previous answer was tall, show the start of the new one.
      const top = box.getBoundingClientRect().top + 12
      const target = host.clientHeight >= box.clientHeight ? top : Math.max(top, swap.start)
      box.scrollTop += host.getBoundingClientRect().top - target
    }
    if (swap.focus) host.querySelector<HTMLElement>(swap.focus)?.focus({ preventScroll: true })
    if (!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      for (const block of host.querySelectorAll<HTMLElement>(
        '.message-main > :not(.message-foot), .live-body',
      )) {
        block.animate?.(
          [
            { opacity: 0.2, transform: 'translateX(' + swap.dir * 22 + '%)' },
            { opacity: 1, transform: 'none' },
          ],
          { duration: 235, easing: 'cubic-bezier(.22,.74,.28,1)' },
        )
      }
    }
  }, [active?.row?.id, active?.round, active?.author, slide.ref])
  function nextTab(e: KeyboardEvent) {
    const target = (
      {
        ArrowLeft: (index + members.length - 1) % members.length,
        ArrowRight: (index + 1) % members.length,
        Home: 0,
        End: members.length - 1,
      } as Record<string, number>
    )[e.key]
    if (target === undefined) return
    e.preventDefault()
    shift(members[target], '[role=tab][aria-selected=true]')
  }
  if (!active)
    return job ? (
      <div className="live">
        <i className="dot pulse" />
        正在整理回复…
      </div>
    ) : null
  const label = (i: number) => uid + '-member-' + i
  const panelId = (i: number) => uid + '-answer-' + i
  const panel = multi ? { id: panelId(index), label: label(index) } : undefined
  const tabs =
    multi || rounds.length > 1 ? (
      <div className="answer-switch">
        {rounds.length > 1 && (
          <select
            className="round-switch"
            aria-label="讨论轮次"
            value={active.round}
            onChange={(e) => {
              const group = replies.filter((r) => r.round === Number(e.target.value))
              shift(group.find((r) => r.author === active.author) || defaultReply(group), 'select')
            }}
          >
            {rounds.map((n) => (
              <option key={n} value={n}>
                第 {n} 轮{replies.some((r) => r.round === n && pending(r)) ? ' · 待审' : ''}
              </option>
            ))}
          </select>
        )}
        {multi && (
          <div className="reply-tabs" role="tablist" aria-label="切换成员回答" onKeyDown={nextTab}>
            {members.map((r, i) => {
              const flag = status(r, pending(r))
              const provider =
                r.row?.meta.provider || t.members.find((m) => m.id === r.member)?.provider
              const sameName = r.row && members.some((m) => m !== r && m.author === r.author)
              const title = [
                r.author,
                sameName ? '#' + r.row?.id : '',
                r.lead ? '主答' : r.row?.meta.part === 'advice' ? '独立意见' : '',
                flag,
              ]
                .filter(Boolean)
                .join(' · ')
              return (
                <button
                  type="button"
                  role="tab"
                  key={r.row?.id || r.author}
                  id={label(i)}
                  aria-controls={panelId(i)}
                  aria-selected={r === active}
                  tabIndex={r === active ? 0 : -1}
                  aria-label={title}
                  title={title}
                  onClick={() => shift(r, '[role=tab][aria-selected=true]')}
                >
                  <Badge name={r.author} provider={provider} small />
                  <span className="reply-name">{r.author}</span>
                  {sameName && <span className="reply-index">#{r.row?.id}</span>}
                  {r.lead && <i className="lead-marker" aria-hidden />}
                  {!r.row ? (
                    <i className="dot pulse" />
                  ) : r.row.kind === 'error' ? (
                    <CircleAlert className="reply-error" size={12} />
                  ) : r.row.kind === 'skip' ? (
                    <Minus size={13} />
                  ) : pending(r) ? (
                    <CheckCheck size={13} />
                  ) : flag ? (
                    <TriangleAlert size={12} />
                  ) : null}
                </button>
              )
            })}
          </div>
        )}
      </div>
    ) : null
  const prompt = active.member && parts[active.member]
  const working =
    job?.phase === 'advice'
      ? '正在独立核对'
      : job?.phase === 'lead'
        ? '正在汇总答复'
        : job && job.rounds > 1
          ? '正在讨论 · ' + job.round + '/' + job.rounds
          : '正在回复'
  return (
    <div className="reply-deck" {...slide}>
      {multi &&
        members.map(
          (r, i) =>
            r !== active && (
              <div key={i} hidden role="tabpanel" id={panelId(i)} aria-labelledby={label(i)} />
            ),
        )}
      {active.row ? (
        <MessageView
          key={active.row.id}
          r={active.row}
          actions={actions}
          switcher={tabs}
          panel={panel}
        />
      ) : (
        <section
          role={panel ? 'tabpanel' : undefined}
          id={panel?.id}
          aria-labelledby={panel?.label}
          className="live"
        >
          <div className="live-body">
            <div>
              <i className="dot pulse" />
              {active.author} {working}
            </div>
            {prompt && <MessageBody value={prompt} plain />}
          </div>
          {tabs && <footer className="message-foot">{tabs}</footer>}
        </section>
      )}
      {active.row && job && !waiting.length && (
        <div className="live">
          <i className="dot pulse" />
          {working}…
        </div>
      )}
    </div>
  )
}
