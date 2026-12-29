import {
  alignChat,
  chatPlace,
  measureChat,
  saveChatPlace,
  reading,
  saveReading,
  type Reading,
  type Place,
} from './resume'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, ChevronRight, Quote, TriangleAlert, X } from 'lucide-react'
import { useLab, rpc, type Page, fmtDate, fmtTime } from './api'
import { IconButton, Wave, Loading, Blank } from './bits'
import Composer from './Composer'
import { MessageView } from './MessageView'
import QuestionRail from './QuestionRail'
import ReplyDeck from './ReplyDeck'
import { groupTurns, contains, feedStamp, questionLabel, type Turn } from './turns'

function showTurn(view: Reading, id: number, open: boolean) {
  const toggle = (ids: number[], add: boolean) => {
    const rest = ids.filter((i) => i !== id)
    return add ? [...rest, id].slice(-256) : rest
  }
  return { ...view, open: toggle(view.open, open), closed: toggle(view.closed, !open) }
}
function pickReply(view: Reading, turn: Turn, mid?: number) {
  const rest = view.picks.filter((n) => !turn.rows.some((r) => r.id === n))
  return { ...view, picks: mid ? [...rest, mid].slice(-256) : rest }
}

export default function Chat({
  version,
  preset,
  jump,
}: {
  version: number
  preset?: {
    member?: string
    s?: string
    note?: boolean
    file?: string
    tick: number
  }
  jump?: { id: number; at: number }
}) {
  const { b, t, job, fail, call, modal, toast, draft } = useLab()
  const [writingNote, setWritingNote] = useState(false)
  const [page, put] = useState<Page>()
  const [selected, choose] = useState<number[]>([])
  const [historic, history] = useState(false)
  const [changed, changedBelow] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const req = useRef(0)
  const [seeking, seek] = useState(false)
  const synced = useRef<number | undefined>(undefined)
  const feed = useRef<ReturnType<typeof feedStamp> | undefined>(undefined)
  const resetTop = useRef(false)
  const near = useRef(true)
  const pendingJump = useRef(0)
  const id = t.id
  const initialVersion = useRef(version)
  const lastActive = useRef(job?.batch)
  const [start] = useState(() => (jump ? undefined : chatPlace(b, id)))
  const restoring = useRef(start)
  const align = useRef<Place | undefined>(undefined)
  const [view, setView] = useState(() => reading(b, id))
  const [target, locate] = useState<number>()
  const preserve = useRef<{ id: number; top: number } | null>(null)
  const items = page?.messages || []
  const turns = useMemo(() => groupTurns(items), [page])
  const liveTurn =
    job &&
    turns.find((g) => {
      const source = g.question || g.rows[0]
      return source.topic === job.topic && source.meta.batch === job.batch
    })
  const questions = turns.filter((x) => x.question)
  const focused = turns.find((g) => target !== undefined && contains(g, target))
  const newest = historic && page?.hasAfter ? undefined : questions.at(-1)
  const pending = new Set(t.approvals.filter((a) => a.status === 'pending').map((a) => a.mid))
  const layout = turns.map((turn) => {
    const running = turn === liveTurn ? job : undefined
    const review = turn.rows.some((r) => pending.has(r.id))
    const collapsible = !!(
      turn.question &&
      turn.rows.length &&
      !running &&
      !selected.some((n) => contains(turn, n))
    )
    const folded =
      collapsible &&
      (view.closed.includes(turn.id) ||
        (!view.all && turn !== newest && !view.open.includes(turn.id) && !review))
    const picked = turn.rows.find((r) => view.picks.includes(r.id))?.id
    return { turn, running, review, collapsible, folded, picked }
  })
  const allOpen = layout.every((g) => !g.folded)
  useLayoutEffect(() => {
    saveReading(b, id, view)
  }, [id, view])
  function rememberChoice(turn: Turn, mid?: number) {
    near.current = false
    locate(undefined)
    setView((v) => pickReply(v, turn, mid))
  }
  function toggle(turn: Turn, open: boolean) {
    keepPosition(turn.id)
    if (!open && focused === turn) locate(undefined)
    setView((v) => showTurn(v, turn.id, open))
  }
  function keepPosition(n?: number) {
    const box = list.current
    if (!box) return
    const edge = box.getBoundingClientRect().top
    const row = n
      ? box.querySelector<HTMLElement>('[data-question="' + n + '"]')
      : Array.from(box.querySelectorAll<HTMLElement>('[data-question]')).find(
          (x) => x.getBoundingClientRect().bottom >= edge,
        )
    if (row)
      preserve.current = {
        id: Number(row.dataset.question),
        top: Math.max(edge, row.getBoundingClientRect().top),
      }
    near.current = false
  }
  useLayoutEffect(() => {
    const mark = preserve.current
    if (!mark || !list.current) return
    preserve.current = null
    const row = list.current.querySelector<HTMLElement>('[data-question="' + mark.id + '"]')
    if (row) list.current.scrollTop += row.getBoundingClientRect().top - mark.top
  }, [view])
  function reveal(turn: Turn, n: number) {
    setView((previous) => {
      const visible = turn.question ? showTurn(previous, turn.id, true) : previous
      return turn.rows.some((r) => r.id === n) ? pickReply(visible, turn, n) : visible
    })
  }
  const load = (
    params: Record<string, unknown> = {},
    mode: 'latest' | 'page' | 'refresh' | Place = 'latest',
  ) => {
    const request = ++req.current
    const resume = typeof mode === 'object' ? mode : undefined
    seek(mode === 'page' || !!resume)
    if (mode !== 'refresh') locate(undefined)
    void rpc<Page>('messages', { topic: id, timeline: true, ...params })
      .then((p) => {
        if (req.current !== request) return
        if (resume) {
          const present = p.messages.some((m) => m.id === resume.anchor)
          // The latest page may have advanced while the app was closed.
          // Seek to the saved window with one bounded query in that case.
          if (!present && !params.before) {
            load({ before: resume.last + 1, limit: resume.count }, resume)
            return
          }
          restoring.current = undefined
          if (!present) {
            latest()
            return
          }
          // Old releases stored open opinion blocks instead of a selected member.
          const group = groupTurns(p.messages).find((g) => contains(g, resume.anchor))
          if (group?.rows.some((r) => r.id === resume.anchor)) reveal(group, resume.anchor)
          align.current = resume
          history(!!params.before)
          near.current = false
          put(p)
          return
        }
        if (!p.messages.length && mode === 'page' && params.after) {
          latest()
          return
        }
        if (mode !== 'refresh') near.current = mode === 'latest'
        if (mode === 'page') {
          resetTop.current = true
          history(true)
        }
        put(p)
      })
      .catch((e) => {
        if (req.current === request) fail(e)
      })
      .finally(() => {
        if (req.current === request) seek(false)
      })
  }
  function latest() {
    restoring.current = undefined
    align.current = undefined
    saveChatPlace(b, id)
    history(false)
    near.current = true
    changedBelow(false)
    pendingJump.current = 0
    load()
  }
  useEffect(() => {
    // A sync must never cancel an explicit jump. Coalesce updates while
    // navigating, then refresh the destination, not the page we just left.
    if (synced.current === version) return
    const stamp = feedStamp(id, b.topics)
    const previous = feed.current
    const regrouped = previous && previous.scope !== stamp.scope
    if (seeking && !regrouped) return
    synced.current = version
    feed.current = stamp
    const resume = restoring.current
    const previousJob = lastActive.current
    lastActive.current = job?.batch
    if (regrouped) {
      // Discard stale bodies, selection and index together after a split.
      choose([])
      put(undefined)
      latest()
      return
    }
    if (jump && !page && version === initialVersion.current) return
    if (page && !job && !previousJob && previous?.count === stamp.count) return
    if (resume && !jump)
      load(resume.historic ? { before: resume.last + 1, limit: resume.count } : {}, resume)
    else if (!historic && near.current) load()
    else if (!historic && (job || previousJob)) {
      // A switched member must finish updating even while reading above the bottom.
      load({}, 'refresh')
    } else if (
      historic &&
      items.some(
        (r) =>
          r.topic === id &&
          r.meta.batch &&
          (r.meta.batch === job?.batch || r.meta.batch === previousJob),
      )
    ) {
      // The reader can reach a running discussion from history as well.
      // Keep the same upper edge while the final replies replace drafts.
      const first = items[0].id
      load({ ...(first > 1 ? { after: first - 1 } : { around: first }), limit: 80 }, 'refresh')
    } else changedBelow(true)
  }, [version, seeking])
  function navigate(n: number) {
    restoring.current = undefined
    align.current = undefined
    const request = ++req.current
    resetTop.current = false
    const showTarget = (turn: Turn, p?: Page) => {
      near.current = false
      pendingJump.current = n
      if (p) {
        history(true)
        put(p)
      }
      reveal(turn, n)
      locate(n)
    }
    const turn = turns.find((g) => contains(g, n))
    seek(!turn)
    if (turn) return showTarget(turn)
    void call<Page>('messages', { around: n })
      .then((p) => {
        if (request !== req.current) return
        const group = groupTurns(p.messages).find((g) => contains(g, n))
        if (!group) {
          toast('找不到此记录。')
          if (!page) latest()
          return
        }
        showTarget(group, p)
      })
      .catch((e) => {
        if (request === req.current) {
          fail(e)
          if (!page) latest()
        }
      })
      .finally(() => {
        if (req.current === request) seek(false)
      })
  }
  useEffect(() => {
    if (jump) navigate(jump.id)
  }, [jump])
  useLayoutEffect(() => {
    const n = pendingJump.current
    const box = list.current
    if (!n || !box) return
    const el = box.querySelector<HTMLElement>('[data-id="' + n + '"]')
    if (!el) return
    pendingJump.current = 0
    const align = () => el.scrollIntoView({ block: 'start' })
    align()
    el.classList.add('highlight')
    const timer = window.setTimeout(() => el.classList.remove('highlight'), 1550)
    const observer = new ResizeObserver(align)
    if (box.firstElementChild) observer.observe(box.firstElementChild)
    const events = ['wheel', 'pointerdown', 'touchstart', 'keydown']
    const stop = () => {
      observer.disconnect()
      for (const name of events) box.removeEventListener(name, stop)
    }
    for (const name of events) box.addEventListener(name, stop, { passive: true })
    const settle = window.setTimeout(stop, 1000)
    return () => {
      window.clearTimeout(settle)
      window.clearTimeout(timer)
      stop()
      el.classList.remove('highlight')
    }
  }, [view, page, target])
  const frontPage = !historic && items.length === 1 && items[0].kind === 'guide'
  useLayoutEffect(() => {
    const box = list.current
    if (!box || !page) return
    if (pendingJump.current || target) return
    if (align.current) {
      const mark = align.current
      align.current = undefined
      alignChat(box, mark)
      // Formulae and Markdown can finish after the first layout pass.
      // A user gesture always wins over a pending position correction.
      let live = true
      const settle = () => {
        if (live) alignChat(box, mark)
      }
      const observer = new ResizeObserver(settle)
      if (box.firstElementChild) observer.observe(box.firstElementChild)
      const events = ['wheel', 'pointerdown', 'keydown', 'touchstart']
      function stop() {
        live = false
        observer.disconnect()
        for (const name of events) box?.removeEventListener(name, stop)
      }
      for (const name of events) box.addEventListener(name, stop, { passive: true })
      const timer = window.setTimeout(stop, 1200)
      return () => {
        window.clearTimeout(timer)
        stop()
      }
    }
    if (near.current) box.scrollTop = frontPage ? 0 : box.scrollHeight
    else if (resetTop.current) box.scrollTop = 0
    resetTop.current = false
  }, [page])
  useEffect(() => {
    const box = list.current
    if (!box || !page?.messages.length) return
    const watcher = new ResizeObserver(() => {
      if (near.current) box.scrollTop = frontPage ? 0 : box.scrollHeight
    })
    if (box.firstElementChild) watcher.observe(box.firstElementChild)
    return () => watcher.disconnect()
  }, [page])
  useLayoutEffect(() => {
    const el = list.current
    if (!el || !items.length) return
    let timer = 0
    function checkpoint() {
      window.clearTimeout(timer)
      if (!el || !el.clientHeight || restoring.current) return
      saveChatPlace(
        b,
        id,
        near.current && !historic
          ? undefined
          : measureChat(el, items[items.length - 1].id, items.length, historic),
      )
    }
    const schedule = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(checkpoint, 150)
    }
    el.addEventListener('scroll', schedule, { passive: true })
    el.addEventListener('toggle', schedule, true)
    window.addEventListener('pagehide', checkpoint)
    window.addEventListener('ailab-before-quit', checkpoint)
    schedule()
    return () => {
      el.removeEventListener('scroll', schedule)
      el.removeEventListener('toggle', schedule, true)
      window.removeEventListener('pagehide', checkpoint)
      window.removeEventListener('ailab-before-quit', checkpoint)
      checkpoint()
    }
  }, [page, historic, id])
  const source = historic
    ? items.find((r) => r.id === target && ['user', 'answer', 'archive'].includes(r.kind))
    : undefined
  function setPinned(mid: number, pinned: boolean) {
    put(
      (p) =>
        p && {
          ...p,
          messages: p.messages.map((r) => (r.id === mid ? { ...r, pinned } : r)),
        },
    )
  }
  const actions = { selected, select, setPinned }
  const empty = !!page && !items.length && !job && !historic
  const localOnly =
    b.clientMode === 'offline' ||
    (b.clientMode === 'on' &&
      !t.members.some((m) => m.enabled && b.providers[m.provider]?.available))
  function select(n: number) {
    choose((a) => (a.includes(n) ? a.filter((i) => i !== n) : a.length < 100 ? [...a, n] : a))
  }
  return (
    <section className={'stage ' + (empty ? 'empty' : '')}>
      {!page && <Loading />}
      {empty ? (
        <div className="welcome">
          <Wave />
          <h1>{t.focus ? t.title : writingNote ? '先记下你的想法' : '想让我做什么？'}</h1>
          <p>
            {t.focus ||
              (writingNote
                ? localOnly
                  ? '笔记保存在这台电脑上。需要对话时，点下方的「连接 AI」。'
                  : '笔记保存在这台电脑上。点左下角的「笔记」可切换到已连接的成员。'
                : localOnly
                  ? '点下方的「连接 AI」配置客户端，或者在左下角选择「仅记笔记」。'
                  : '直接交代目标就好。想听不同意见时，在开头 @ 多位成员。')}
          </p>
        </div>
      ) : (
        <div className="conversation-reader">
          <div
            className={'timeline' + (frontPage ? ' front-page' : '')}
            ref={list}
            onScroll={(e) => {
              const el = e.currentTarget
              near.current =
                !historic &&
                (frontPage
                  ? el.scrollTop < 4
                  : el.scrollHeight - el.scrollTop - el.clientHeight < 65)
              if (near.current && changed) latest()
            }}
          >
            <div className="stream">
              {!!items.length && (page?.hasBefore ?? page?.more) && (
                <button className="paging" onClick={() => load({ before: items[0].id }, 'page')}>
                  <ArrowUp size={13} />
                  {page?.archived ? '翻看迁入前的原始记录' : '更早的记录'}
                </button>
              )}
              {historic && !items.length && <Blank>已到历史开头。</Blank>}
              {layout.map(({ turn, running, review, collapsible, folded, picked }, i) => {
                const { question: q, rows } = turn
                const first = q || rows[0]
                const last = i ? turns[i - 1].question || turns[i - 1].rows[0] : undefined
                return (
                  <div
                    className={'turn' + (folded ? ' folded' : '')}
                    key={turn.id}
                    data-question={q?.id}
                  >
                    {first.kind !== 'guide' &&
                      (!last || fmtDate(last.ts) !== fmtDate(first.ts)) && (
                        <div className="day">{fmtDate(first.ts)}</div>
                      )}
                    {q && folded ? (
                      <button
                        type="button"
                        className="closed-turn"
                        data-group={q.id}
                        aria-expanded="false"
                        aria-label={'展开问答 #' + q.id + ' ' + questionLabel(q.body)}
                        onClick={() => toggle(turn, true)}
                      >
                        <ChevronRight size={15} />
                        <span>{questionLabel(q.body)}</span>
                        {review && <small>待审</small>}
                        {rows.some((r) => r.kind === 'error' || r.meta.warnings?.length) && (
                          <TriangleAlert size={13} aria-label="本次问答有提示" />
                        )}
                        {q.topic !== t.id && <small className="origin">{q.topic_title}</small>}
                        <time title={fmtDate(q.ts)}>{fmtTime(q.ts)}</time>
                      </button>
                    ) : (
                      <>
                        {q && (
                          <MessageView
                            r={q}
                            actions={actions}
                            collapse={collapsible ? () => toggle(turn, false) : undefined}
                          />
                        )}
                        <ReplyDeck
                          turn={turn}
                          picked={picked}
                          actions={actions}
                          job={running}
                          choose={(mid) => rememberChoice(turn, mid)}
                        />
                      </>
                    )}
                  </div>
                )
              })}
              {historic && !!items.length && page?.hasAfter !== false && (
                <button
                  className="paging"
                  onClick={() => {
                    load({ after: items[items.length - 1].id }, 'page')
                  }}
                >
                  后续记录
                  <ArrowDown size={13} />
                </button>
              )}
              {job && page && !historic && !liveTurn && (
                <ReplyDeck
                  key={job.batch}
                  turn={{ id: 0, rows: [] }}
                  job={job}
                  actions={actions}
                  choose={() => {}}
                />
              )}
            </div>
          </div>
          {page && !!items.length && (
            <QuestionRail
              page={page}
              timeline={list}
              jump={navigate}
              all={allOpen}
              focused={focused?.question?.id}
              fold={
                layout.some((g) => g.collapsible && (g.folded || g.turn !== newest))
                  ? () => {
                      keepPosition()
                      if (allOpen) locate(undefined)
                      setView((v) => ({ ...v, all: !allOpen, open: [], closed: [] }))
                    }
                  : undefined
              }
            />
          )}
        </div>
      )}
      {selected.length > 0 ? (
        <div className="selection">
          <b>已选 {selected.length} 条</b>
          <button
            onClick={() => {
              modal({ type: 'split', source: t.id, ids: selected })
              choose([])
            }}
          >
            拆为子课题
          </button>
          <button
            onClick={() => {
              modal({ type: 'card', ids: selected.slice(0, 12) })
              choose([])
            }}
          >
            记录要点
          </button>
          <IconButton label="取消选择" onClick={() => choose([])}>
            <X />
          </IconButton>
        </div>
      ) : (
        (historic || changed) && (
          <div className="selection source-actions">
            {source && (
              <button onClick={() => draft('#' + source.id + ' ')} title="只将原文编号放入草稿">
                <Quote size={14} /> 接着问 #{source.id}
              </button>
            )}
            <button onClick={latest}>
              回到最新 <ArrowDown size={14} />
            </button>
          </div>
        )
      )}
      <Composer preset={preset} sent={latest} onNote={setWritingNote} />
    </section>
  )
}
