import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { ChevronDown, ChevronUp, FoldVertical, UnfoldVertical } from 'lucide-react'
import { rpc, useLab, type Page, type Questions } from './api'
import { isQuestion, questionLabel } from './turns'

interface Props {
  page: Page
  timeline: RefObject<HTMLDivElement | null>
  jump: (id: number) => void
  fold?: () => void
  all: boolean
  focused?: number
}
const size = 80

export default function QuestionRail({ page, timeline, jump, fold, all, focused }: Props) {
  const { t, fail } = useLab()
  const host = useRef<HTMLElement>(null)
  const strip = useRef<HTMLDivElement>(null)
  const [active, setActive] = useState<number>()
  const [label, preview] = useState<{ text: string; top: number }>()
  const [windowed, setWindow] = useState<Questions>()
  const request = useRef(0)
  const pageQuestions = useMemo(() => page.messages.filter(isQuestion), [page])
  const start = page.messages[0]?.id
  const end = page.messages.at(-1)?.id
  const remote = !!(page.more || page.hasBefore || page.hasAfter)
  const [manual, selectWindow] = useState(false)
  const [overflow, setOverflow] = useState({ top: false, bottom: false })
  const scrollable = overflow.top || overflow.bottom
  const showEnd = useRef(false)
  const items = windowed?.questions || pageQuestions
  // Move through every visible group before requesting a different index
  // window. Otherwise the up button could jump over dozens of hidden ticks.
  function scrollIndex(older: boolean) {
    preview(undefined)
    const box = strip.current
    if (
      box &&
      (older ? box.scrollTop > 1 : box.scrollTop + box.clientHeight < box.scrollHeight - 1)
    ) {
      box.scrollTop += (older ? -1 : 1) * Math.max(18, box.clientHeight - 18)
      return
    }
    if (older ? windowed?.hasBefore : windowed?.hasAfter)
      fetchIndex(older ? { before: items[0].id } : { after: items.at(-1)!.id }, true)
  }
  function fetchIndex(
    pivot: { before?: number; after?: number; around?: number },
    manualNav = false,
  ) {
    const gen = ++request.current
    void rpc<Questions>('questions', { topic: t.id, limit: size, ...pivot })
      .then((data) => {
        if (gen !== request.current || !Array.isArray(data?.questions)) return
        showEnd.current = !!pivot.before
        selectWindow(manualNav)
        setWindow(data)
        preview(undefined)
      })
      .catch((e) => {
        if (gen === request.current) fail(e)
      })
  }
  // A complete page already has every label. For long discussions, use a
  // separate bounded query so jumping to old questions never loads their bodies.
  useEffect(() => {
    setWindow(undefined)
    selectWindow(false)
    preview(undefined)
    if (remote && start)
      fetchIndex(
        page.hasAfter
          ? { around: pageQuestions[Math.floor(pageQuestions.length / 2)]?.id || start }
          : {},
      )
    return () => {
      ++request.current
    }
  }, [t.id, start, end, remote, page.hasAfter, pageQuestions.length])
  useLayoutEffect(() => {
    const box = timeline.current
    if (!box) return
    let frame = 0
    const update = () => {
      frame = 0
      const bounds = box.getBoundingClientRect()
      const boundary = bounds.top + Math.min(120, box.clientHeight * 0.28)
      const rows = Array.from(box.querySelectorAll<HTMLElement>('[data-question]'))
      let current: HTMLElement | undefined = rows[0]
      if (box.scrollHeight - box.scrollTop - box.clientHeight < 3) {
        current = rows.at(-1)
        // A short turn near the end can be visible yet never reach the top.
        const requested = focused && rows.find((el) => Number(el.dataset.question) === focused)
        if (requested && requested.getBoundingClientRect().top >= bounds.top) current = requested
      } else {
        for (const row of rows) {
          if (row.getBoundingClientRect().top > boundary) break
          current = row
        }
      }
      setActive(current ? Number(current.dataset.question) : undefined)
    }
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    const observer = new ResizeObserver(schedule)
    if (box.firstElementChild) observer.observe(box.firstElementChild)
    box.addEventListener('scroll', schedule, { passive: true })
    return () => {
      observer.disconnect()
      box.removeEventListener('scroll', schedule)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [page, timeline, focused])
  useLayoutEffect(() => {
    if (manual && strip.current)
      strip.current.scrollTop = showEnd.current ? strip.current.scrollHeight : 0
  }, [windowed, manual])
  useLayoutEffect(() => {
    const box = strip.current,
      node = box?.querySelector<HTMLElement>('[aria-current=true]')
    if (!node || !box || manual) return
    const offset = node.getBoundingClientRect().top - box.getBoundingClientRect().top
    if (offset < 0 || offset + node.offsetHeight > box.clientHeight)
      box.scrollTop += offset - box.clientHeight / 2
  }, [items, active, manual, scrollable])
  useLayoutEffect(() => {
    const box = strip.current
    if (!box) return
    const check = () => {
      const top = box.scrollTop > 1
      const bottom = box.scrollHeight > box.scrollTop + box.clientHeight + 1
      setOverflow((old) => (top === old.top && bottom === old.bottom ? old : { top, bottom }))
    }
    check()
    const observer = new ResizeObserver(check)
    observer.observe(box)
    box.addEventListener('scroll', check, { passive: true })
    return () => {
      observer.disconnect()
      box.removeEventListener('scroll', check)
    }
  }, [items])
  function hint(el: HTMLElement, text: string) {
    const r = el.getBoundingClientRect()
    const top = r.top + r.height / 2 - (host.current?.getBoundingClientRect().top || 0)
    preview({ text, top })
  }
  function tooltip(text: string) {
    return {
      onMouseEnter: (e: React.MouseEvent<HTMLButtonElement>) => hint(e.currentTarget, text),
      onMouseLeave: () => preview(undefined),
      onFocus: (e: React.FocusEvent<HTMLButtonElement>) => {
        if (e.currentTarget.matches(':focus-visible')) hint(e.currentTarget, text)
      },
      onBlur: () => preview(undefined),
    }
  }
  if (!items.length && !fold) return null
  const inView = items.some((q) => q.id === active)
  const mode = all ? '收起之前的问答' : '展开全部问答'
  return (
    <nav
      className="question-rail"
      aria-label="问题导航"
      ref={host}
      onKeyDown={(e) => {
        if (e.key === 'Escape') preview(undefined)
      }}
    >
      {fold && (
        <button
          className="rail-fold"
          onClick={() => {
            preview(undefined)
            fold()
          }}
          aria-label={mode}
          {...tooltip(mode)}
        >
          {all ? <FoldVertical size={15} /> : <UnfoldVertical size={15} />}
        </button>
      )}
      {!!items.length &&
        (windowed?.hasBefore || overflow.top ? (
          <button
            aria-label="更早的问题"
            {...tooltip('更早的问题')}
            onClick={() => scrollIndex(true)}
          >
            <ChevronUp size={15} />
          </button>
        ) : (
          scrollable && <span aria-hidden className="rail-spacer" />
        ))}
      <div
        className="question-ticks"
        ref={strip}
        onScroll={() => preview(undefined)}
        onKeyDown={(e) => {
          const buttons = Array.from(e.currentTarget.querySelectorAll('button'))
          const i = buttons.indexOf(e.target as HTMLButtonElement)
          const index = (
            {
              ArrowUp: Math.max(0, i - 1),
              ArrowDown: Math.min(i + 1, buttons.length - 1),
              Home: 0,
              End: buttons.length - 1,
            } as Record<string, number>
          )[e.key]
          if (index !== undefined) {
            e.preventDefault()
            buttons[index]?.focus()
          }
        }}
      >
        {items.map((q, i) => {
          const text = questionLabel(q.body)
          return (
            <button
              key={q.id}
              aria-current={q.id === active ? 'true' : undefined}
              aria-label={'跳到问题 #' + q.id + ' ' + text}
              tabIndex={q.id === active || (!inView && !i) ? 0 : -1}
              {...tooltip(text)}
              onClick={() => {
                preview(undefined)
                selectWindow(false)
                jump(q.id)
              }}
            >
              <i />
            </button>
          )
        })}
      </div>
      {!!items.length &&
        (windowed?.hasAfter || overflow.bottom ? (
          <button
            aria-label="较新的问题"
            {...tooltip('较新的问题')}
            onClick={() => scrollIndex(false)}
          >
            <ChevronDown size={15} />
          </button>
        ) : (
          scrollable && <span aria-hidden className="rail-spacer" />
        ))}
      {label && (
        <div className="question-preview" aria-hidden style={{ top: label.top }}>
          {label.text}
        </div>
      )}
    </nav>
  )
}
