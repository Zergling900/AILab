import { alignChat, chatPlace, measureChat, saveChatPlace, type Place } from './resume'
import { shortcut } from './desktop'
import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  ArrowDown,
  ArrowUp,
  BookPlus,
  Check,
  CheckCheck,
  ChevronRight,
  Copy,
  GitBranch,
  GripVertical,
  Info,
  Pin,
  PinOff,
  Quote,
  TriangleAlert,
  X,
} from 'lucide-react'
import {
  useLab,
  rpc,
  listenEngine,
  type Job,
  type Page,
  type Message,
  fmtDate,
  fmtTime,
  number,
} from './api'
import { IconButton, Badge, Wave, Loading, Blank } from './bits'
import Composer from './Composer'
import { Contours } from './Contours'
const Markdown = lazy(() => import('./Markdown'))

function MessageView({
  r,
  selected,
  choose,
  dragIds,
}: {
  r: Message
  selected: boolean
  choose: () => void
  dragIds: number[]
}) {
  const { t, go, call, modal, change, fail, toast, draft } = useLab()
  const [details, more] = useState(false)
  const [full, expand] = useState('')
  const imported = r.meta.imported
  const asMarkdown =
    r.kind === 'guide' ||
    r.kind === 'answer' ||
    (r.kind === 'archive' &&
      (!imported ||
        /\.(md|markdown)$/i.test(imported.name) ||
        (imported.format === '对话' && !imported.url) ||
        imported.name === '粘贴的资料'))
  const stat = r.meta.stats
  const trace = r.meta.trace
  const approvals = t.approvals.filter((a) => a.mid === r.id)
  const mine = r.kind === 'user' || r.kind === 'note'
  async function copy() {
    const text =
      r.clipped && !full ? (await call<Message>('full', { id: r.id })).body : full || r.body
    try {
      await navigator.clipboard.writeText(text)
      toast('已拷贝')
    } catch {
      const box = document.createElement('textarea')
      box.value = text
      document.body.appendChild(box)
      box.select()
      const ok = document.execCommand('copy')
      box.remove()
      toast(ok ? '已拷贝' : '请选中原文后按 ' + shortcut('C'))
    }
  }
  if (r.kind === 'notice')
    return (
      <div data-id={r.id} className="notice">
        {r.body}
      </div>
    )
  return (
    <article
      data-id={r.id}
      className={'message ' + (mine ? 'mine ' : '') + (selected ? 'chosen ' : '') + r.kind}
    >
      <div
        className="drag-message"
        data-transfer={JSON.stringify({ topic: t.id, ids: dragIds })}
        onClick={choose}
        title="选择消息或拖到侧栏拆分课题"
      >
        {selected ? <Check size={14} /> : <GripVertical size={16} />}
      </div>
      {r.kind !== 'guide' && <Badge name={r.author} provider={r.meta.provider} />}
      <div className="message-main">
        <div className="message-head">
          <strong>{r.author}</strong>
          {r.meta.part === 'lead' && <span className="tag lead">主答</span>}
          {r.meta.part === 'advice' && <span className="tag">独立意见</span>}
          {r.kind === 'note' && <span className="tag">笔记</span>}
          {r.topic !== t.id && (
            <button className="tag" onClick={() => go(r.topic, r.id)} title="回到原课题">
              {r.topic_title}
            </button>
          )}
          {imported &&
            (imported.format === '链接' ? (
              <button
                className="tag intake-origin"
                title={imported.url}
                onClick={() => void call('web.open', { url: imported.url }).catch(fail)}
              >
                打开来源 ↗
              </button>
            ) : (
              <button
                className="tag intake-origin"
                title={'查看来源 · ' + imported.name}
                onClick={() => more(!details)}
              >
                导入 · {imported.location || imported.format}
              </button>
            ))}
          {r.origin != null && <small>原 [{String(r.origin).padStart(3, '0')}]</small>}
          <button
            className="number-label"
            title="查看出处、用量及更多操作"
            onClick={() => more(!details)}
          >
            #{r.id}
          </button>
          <time title={fmtDate(r.ts)}>{r.kind === 'guide' ? fmtDate(r.ts) : fmtTime(r.ts)}</time>
          {!!r.pinned && <Pin size={12} className="accent" />}
          <div className="fill" />
          <div className="row-actions">
            {['user', 'answer', 'archive', 'guide'].includes(r.kind) && (
              <IconButton label="引用到对话" onClick={() => draft('#' + r.id + ' ')}>
                <Quote />
              </IconButton>
            )}
            <IconButton label="拷贝原文" onClick={() => void copy().catch(fail)}>
              <Copy />
            </IconButton>
            <IconButton label="详细信息" active={details} onClick={() => more(!details)}>
              <Info />
            </IconButton>
          </div>
        </div>
        {details && (
          <div className="metadata">
            <div className="message-tools">
              <button onClick={() => void change('pin', { id: r.id, on: !r.pinned }).catch(fail)}>
                {r.pinned ? <PinOff size={13} /> : <Pin size={13} />}
                {r.pinned ? '取消置顶' : '置顶为上下文'}
              </button>
              <button
                onClick={() => modal({ type: 'card', ids: [r.id], body: r.body.slice(0, 500) })}
              >
                <BookPlus size={13} />
                加入研究记录
              </button>
              <button onClick={() => modal({ type: 'split', ids: dragIds, source: t.id })}>
                <GitBranch size={13} />
                拆为子课题
              </button>
            </div>
            {imported && (
              <div>
                来源 · {imported.name}
                {imported.title && ' · ' + imported.title} ·{' '}
                {imported.location || '第 ' + imported.index + ' 条'}
                {imported.url && (
                  <>
                    {' '}
                    ·{' '}
                    <button
                      className="text-link"
                      title={imported.url}
                      onClick={() => void call('web.open', { url: imported.url }).catch(fail)}
                    >
                      打开来源 ↗
                    </button>
                  </>
                )}
              </div>
            )}
            {imported && (imported.originalTime ? '原时间 · ' : '导入时间 · ')}
            {fmtDate(r.ts)} {fmtTime(r.ts)} · {r.meta.model || imported?.format || r.kind}
            {r.meta.effort && ' / ' + r.meta.effort}
            {stat && (
              <>
                {' '}
                · {r.meta.resumed ? '已接续' : '新会话'}
                <br />
                输入 {number(stat.input)} · 缓存读取 {number(stat.cached)} · 输出{' '}
                {number(stat.output)} tokens · 递交 {number(r.meta.chars)} 字
              </>
            )}
            {trace && (
              <div className="trace">
                <div>
                  本次递交{' '}
                  {trace.request && (
                    <button className="text-link" onClick={() => go(t.id, trace.request)}>
                      #{trace.request}
                    </button>
                  )}
                  {trace.messages.map((n) => (
                    <button key={n} className="text-link" onClick={() => go(t.id, n)}>
                      #{n}
                      {trace.clipped.includes(n) ? '⁕' : ''}
                    </button>
                  ))}
                  {trace.cards.map((n) => (
                    <span key={n}>K{n}</span>
                  ))}
                  {trace.tasks.map((n) => (
                    <span key={n}>T{n}</span>
                  ))}
                </div>
                {trace.memory && (
                  <div>
                    研究记忆 v{trace.memory.version}
                    {trace.memory.baseline
                      ? ' · 首次按需载入'
                      : trace.memory.changes.length
                        ? ' · 更新 ' + trace.memory.changes.length + ' 项'
                        : r.meta.resumed
                          ? ' · 无新增变更'
                          : ' · 按需重建'}
                    {trace.memory.through < trace.memory.version && ' · 仍有变更待补发'}
                    {trace.memory.profile && ' · 个人说明'}
                    {trace.memory.memo && ' · 成员备忘'}
                    {!!trace.memory.clipped.length &&
                      ' · 仅节选 ' + trace.memory.clipped.join('、')}
                  </div>
                )}
                {!!trace.receipts?.length && (
                  <div>
                    操作回执{' '}
                    {trace.receipts.map((n) => (
                      <button className="text-link" key={n} onClick={() => go(t.id, n)}>
                        #{n}
                      </button>
                    ))}
                  </div>
                )}
                {!!trace.clipped.length && <div>⁕ 仅提供片段</div>}
                {!!trace.missing.length && <div>未提供 {trace.missing.join('、')}</div>}
                {r.meta.resumed && <div>接续会话可能保留更早的内容。</div>}
              </div>
            )}
            {r.meta.to && <> · 发给 {r.meta.to.join('、')}</>}
            {r.meta.refs?.length ? (
              <>
                {' '}
                · 旧引用 {r.meta.refs.map((x) => '[' + String(x).padStart(3, '0') + ']').join(' ')}
              </>
            ) : null}
          </div>
        )}
        {r.meta.files?.map((path) => (
          <small className="tag" key={path}>
            {path}
          </small>
        ))}
        {r.kind === 'guide' && (
          <header className="folio">
            <h1>{r.topic_title || t.title}</h1>
            <Contours seed={r.topic_title || t.title} />
          </header>
        )}
        {asMarkdown ? (
          <Suspense fallback={<div className="plain">{full || r.body}</div>}>
            <Markdown value={full || r.body} />
          </Suspense>
        ) : (
          <div className="plain">
            {r.kind === 'error' && <TriangleAlert size={15} />} {full || r.body}
          </div>
        )}
        {!!r.clipped && !full && (
          <button
            className="text-link"
            onClick={() =>
              void call<Message>('full', { id: r.id })
                .then((x) => expand(x.body))
                .catch(fail)
            }
          >
            展开完整记录
          </button>
        )}
        {r.meta.warnings?.map((x, i) => (
          <div key={i} className="warning">
            {x}
          </div>
        ))}
        {approvals.map((a, i) =>
          a.status === 'pending' ? (
            <button
              key={a.id}
              className="approval"
              onClick={() => modal({ type: 'review', key: a.id })}
            >
              <CheckCheck size={16} />
              查看修改建议 {approvals.length > 1 ? i + 1 : ''}
              <ChevronRight size={15} />
            </button>
          ) : (
            <div className="receipt" key={a.id}>
              <Check size={13} />
              {a.result}
            </div>
          ),
        )}
      </div>
    </article>
  )
}

// Keep originals in place until the lead actually delivered. Never collapse
// across intervening messages, topics or page boundaries.
export function groupReplies(items: Message[]) {
  const complete = new Set(
    items
      .filter((r) => r.meta.part === 'lead' && r.kind === 'answer' && r.meta.batch)
      .map((r) => r.topic + '/' + r.meta.batch),
  )
  const groups: { rows: Message[]; folded: boolean }[] = []
  for (const r of items) {
    const key = r.topic + '/' + r.meta.batch
    const prev = groups[groups.length - 1]
    const folded = r.meta.part === 'advice' && complete.has(key)
    if (
      folded &&
      prev?.folded &&
      prev.rows[0].topic === r.topic &&
      prev.rows[0].meta.batch === r.meta.batch
    ) {
      prev.rows.push(r)
    } else groups.push({ rows: [r], folded })
  }
  return groups
}

function Opinions({
  rows,
  focus,
  inspect,
  children,
}: {
  rows: Message[]
  focus: boolean
  inspect: () => void
  children: React.ReactNode
}) {
  const [expanded, setExpanded] = useState(focus)
  return (
    <details
      className="opinions"
      open={expanded}
      onToggle={(e) => setExpanded(e.currentTarget.open)}
    >
      <summary onClick={inspect}>
        <ChevronRight size={13} />
        <span>独立核对</span>
        <span>
          {rows
            .map(
              (r) =>
                r.author +
                (r.kind === 'error' ? '（未能回复）' : r.kind === 'skip' ? '（跳过）' : ''),
            )
            .join('、')}
        </span>
        {rows.some((r) => r.kind === 'error' || r.meta.warnings?.length) && (
          <TriangleAlert size={13} />
        )}
      </summary>
      {expanded && children}
    </details>
  )
}

// Only this small subtree subscribes to partial replies. In particular, typing
// and streaming do not rerender the 40 archived Markdown documents.
function Live({ job }: { job: Job }) {
  const { t } = useLab()
  const [parts, set] = useState(job.live)
  useEffect(() => set(job.live), [job.live])
  useEffect(() => {
    const release = listenEngine(({ event, payload: p }) => {
      if (
        event === 'draft' &&
        p.topic === job.topic &&
        p.batch === job.batch &&
        p.round === job.round
      ) {
        set((old) => ({ ...old, [p.member]: p.text }))
      }
    })
    return () => {
      void release.then((f) => f())
    }
  }, [job.topic, job.batch, job.round])
  return (
    <section className="live">
      <div>
        <i className="dot pulse" />
        {job.names.join('、') || '工作台'}{' '}
        {job.phase === 'advice'
          ? '正在独立核对'
          : job.phase === 'lead'
            ? '正在汇总答复'
            : job.names.length === 1
              ? '正在回复'
              : '正在讨论'}
        {job.rounds > 1 ? ' · ' + job.round + '/' + job.rounds : ''}
      </div>
      {Object.entries(parts).map(([mid, text]) => (
        <div className="plain" key={mid}>
          <b>{t.members.find((x) => x.id === mid)?.name}</b>　{text}
        </div>
      ))}
    </section>
  )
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
  const near = useRef(true)
  const pendingJump = useRef(0)
  const id = t.id
  const [start] = useState(() => (jump ? undefined : chatPlace(b, id)))
  const restoring = useRef(start)
  const align = useRef<Place | undefined>(undefined)
  const openOnReturn = useRef(start?.open || [])
  const load = (params: Record<string, unknown> = {}, toEnd = true, resume?: Place) => {
    const request = ++req.current
    void rpc<Page>('messages', { topic: id, timeline: true, ...params })
      .then((p) => {
        if (req.current !== request) return
        if (resume) {
          const present = p.messages.some((m) => m.id === resume.anchor)
          // The latest page may have advanced while the app was closed.
          // Seek to the saved window with one bounded query in that case.
          if (!present && !params.before) {
            load({ before: resume.last + 1, limit: resume.count }, false, resume)
            return
          }
          restoring.current = undefined
          if (!present) {
            latest()
            return
          }
          align.current = resume
          history(!!params.before)
          near.current = false
          put(p)
          return
        }
        if (!p.messages.length && params.after) {
          latest()
          return
        }
        near.current = toEnd
        put(p)
      })
      .catch(fail)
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
    const resume = restoring.current
    if (resume && !jump)
      load(resume.historic ? { before: resume.last + 1, limit: resume.count } : {}, false, resume)
    else if (!historic && near.current) load()
    else changedBelow(true)
  }, [version])
  useEffect(() => {
    if (!jump) return
    restoring.current = undefined
    align.current = undefined
    if (list.current?.querySelector('[data-id="' + jump.id + '"]')) {
      highlight(jump.id)
    } else {
      const request = ++req.current
      void call<Page>('messages', { search: '#' + jump.id })
        .then((p) => {
          if (request !== req.current) return
          if (!p.messages.length) {
            toast('找不到此记录。')
            return
          }
          near.current = false
          history(true)
          pendingJump.current = jump.id
          put({ ...p, more: true })
        })
        .catch(fail)
    }
  }, [jump])
  function highlight(n: number) {
    const el = list.current?.querySelector('[data-id="' + n + '"]')
    if (el) {
      near.current = false
      const tall = el.clientHeight > (list.current?.clientHeight || 0) * 0.7
      el.scrollIntoView({ block: tall ? 'start' : 'center' })
      el.classList.add('highlight')
      setTimeout(() => el.classList.remove('highlight'), 1800)
    }
  }
  const items = page?.messages || []
  const frontPage = !historic && items.length === 1 && items[0].kind === 'guide'
  useLayoutEffect(() => {
    const box = list.current
    if (!box || !page) return
    if (pendingJump.current) {
      highlight(pendingJump.current)
      pendingJump.current = 0
      return
    }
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
    else if (historic) box.scrollTop = 0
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
  const source =
    historic && items.length === 1 && ['user', 'answer', 'archive'].includes(items[0].kind)
      ? items[0]
      : undefined
  const groups = groupReplies(items)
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
        <div
          className={'timeline' + (frontPage ? ' front-page' : '')}
          ref={list}
          onScroll={(e) => {
            const el = e.currentTarget
            near.current =
              !historic &&
              (frontPage ? el.scrollTop < 4 : el.scrollHeight - el.scrollTop - el.clientHeight < 65)
            if (near.current && changed) latest()
          }}
        >
          <div className="stream">
            {items.length > 0 && page?.more && (
              <button
                className="paging"
                onClick={() => {
                  history(true)
                  load({ before: items[0].id }, false)
                }}
              >
                <ArrowUp size={13} />
                {page.archived ? '翻看迁入前的原始记录' : '前 40 条'}
              </button>
            )}
            {historic && !items.length && <Blank>已到历史开头。</Blank>}
            {groups.map(({ rows, folded }, i) => {
              const focus = rows.some((r) => r.id === jump?.id) ? jump?.at : undefined
              const messages = rows.map((r) => (
                <MessageView
                  key={r.id}
                  r={r}
                  selected={selected.includes(r.id)}
                  choose={() => select(r.id)}
                  dragIds={selected.includes(r.id) ? selected : [r.id]}
                />
              ))
              return (
                <div key={rows[0].id} data-group={rows[0].id}>
                  {rows[0].kind !== 'guide' &&
                    (!i || fmtDate(rows[0].ts) !== fmtDate(groups[i - 1].rows[0].ts)) && (
                      <div className="day">{fmtDate(rows[0].ts)}</div>
                    )}
                  {folded && !rows.some((r) => selected.includes(r.id)) ? (
                    <Opinions
                      rows={rows}
                      key={focus}
                      focus={!!focus || openOnReturn.current.includes(rows[0].id)}
                      inspect={() => {
                        near.current = false
                      }}
                    >
                      {messages}
                    </Opinions>
                  ) : (
                    messages
                  )}
                </div>
              )
            })}
            {historic && items.length > 0 && (
              <button
                className="paging"
                onClick={() => {
                  load({ after: items[items.length - 1].id }, false)
                }}
              >
                后 40 条<ArrowDown size={13} />
              </button>
            )}
            {job && !historic && (
              <Live job={job} key={job.batch + '-' + job.round + '-' + job.phase} />
            )}
          </div>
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
