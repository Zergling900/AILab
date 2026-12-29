import { shortcut } from './desktop'
import { lazy, Suspense, useState, type ReactNode } from 'react'
import {
  BookPlus,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronRight,
  Copy,
  GitBranch,
  GripVertical,
  Info,
  Pin,
  PinOff,
  Quote,
  TriangleAlert,
  UserRound,
} from 'lucide-react'
import { useLab, type Message, fmtDate, fmtTime, number } from './api'
import { IconButton, Badge } from './bits'
import { isQuestion } from './turns'
import { Contours } from './Contours'

const Markdown = lazy(() => import('./Markdown'))
export function MessageBody({ value, plain = false }: { value: string; plain?: boolean }) {
  if (plain && !/[\\$]/.test(value)) return <div className="plain">{value}</div>
  return (
    <Suspense fallback={<div className="plain">{value}</div>}>
      <Markdown value={value} plain={plain} />
    </Suspense>
  )
}

export type MessageActions = {
  selected: number[]
  select: (id: number) => void
  setPinned: (id: number, pinned: boolean) => void
}
export function MessageView({
  r,
  actions: { selected: ids, select, setPinned },
  switcher,
  collapse,
  panel,
}: {
  r: Message
  actions: MessageActions
  switcher?: ReactNode
  collapse?: () => void
  panel?: { id: string; label: string }
}) {
  const { t, go, call, modal, change, fail, toast, draft } = useLab()
  const [details, more] = useState(false)
  const [full, expand] = useState('')
  const selected = ids.includes(r.id)
  const dragIds = selected ? ids : [r.id]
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
  const mine = isQuestion(r) || r.kind === 'note'
  const body = full || r.body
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
      <div data-id={r.id} data-group={r.id} className="notice">
        {r.body}
      </div>
    )
  return (
    <article
      data-id={r.id}
      data-group={r.id}
      role={panel ? 'tabpanel' : undefined}
      aria-labelledby={panel?.label}
      id={panel?.id}
      className={'message ' + (mine ? 'mine ' : '') + (selected ? 'chosen ' : '') + r.kind}
    >
      <button
        type="button"
        aria-pressed={selected}
        aria-label={'选择消息 #' + r.id}
        className="drag-message"
        data-transfer={JSON.stringify({ topic: t.id, ids: dragIds })}
        onClick={() => select(r.id)}
        title="选择消息或拖到侧栏拆分课题"
      >
        {selected ? <Check size={14} /> : <GripVertical size={16} />}
      </button>
      {mine && r.author === '我' ? (
        <span className="badge" aria-hidden>
          <UserRound size={16} />
        </span>
      ) : (
        r.kind !== 'guide' && <Badge name={r.author} provider={r.meta.provider} />
      )}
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
          <time title={fmtDate(r.ts)}>{r.kind === 'guide' ? fmtDate(r.ts) : fmtTime(r.ts)}</time>
          {!!r.pinned && <Pin size={12} className="accent" />}
          <div className="fill" />
          {collapse && (
            <IconButton
              className="turn-toggle"
              label={'收起问答 #' + r.id}
              onClick={collapse}
              aria-expanded="true"
            >
              <ChevronDown />
            </IconButton>
          )}
        </div>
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
        {asMarkdown || mine || imported?.format === '对话' ? (
          <MessageBody value={body} plain={!asMarkdown} />
        ) : (
          <div className="plain">
            {r.kind === 'error' && <TriangleAlert size={15} />} {body}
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
        <footer className="message-foot">
          <div className="row-actions">
            <IconButton label="拷贝原文" onClick={() => void copy().catch(fail)}>
              <Copy />
            </IconButton>
            {['user', 'answer', 'archive', 'guide', 'note'].includes(r.kind) && (
              <IconButton label="引用到对话" onClick={() => draft('#' + r.id + ' ')}>
                <Quote />
              </IconButton>
            )}
            <button
              type="button"
              aria-label="详细信息"
              aria-expanded={details}
              className="number-label"
              title="查看出处、用量及更多操作"
              onClick={() => more(!details)}
            >
              <Info size={14} /> #{r.id}
            </button>
          </div>

          {switcher}
        </footer>
        {details && (
          <div className="metadata">
            <div className="message-tools">
              <button
                onClick={() =>
                  void change('pin', { id: r.id, on: !r.pinned })
                    .then(() => setPinned(r.id, !r.pinned))
                    .catch(fail)
                }
              >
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
                  {[
                    ...new Set([
                      ...(trace.request ? [trace.request] : []),
                      ...(trace.messages ?? []),
                    ]),
                  ].map((n) => (
                    <button key={n} className="text-link" onClick={() => go(t.id, n)}>
                      #{n}
                      {trace.clipped?.includes(n) ? '⁕' : ''}
                    </button>
                  ))}
                  {trace.cards?.map((n) => (
                    <span key={n}>K{n}</span>
                  ))}
                  {trace.tasks?.map((n) => (
                    <span key={n}>T{n}</span>
                  ))}
                </div>
                {trace.memory && (
                  <div>
                    研究记忆 v{trace.memory.version}
                    {trace.memory.baseline
                      ? ' · 首次按需载入'
                      : trace.memory.changes?.length
                        ? ' · 更新 ' + trace.memory.changes.length + ' 项'
                        : r.meta.resumed
                          ? ' · 无新增变更'
                          : ' · 按需重建'}
                    {trace.memory.through < trace.memory.version && ' · 仍有变更待补发'}
                    {trace.memory.profile && ' · 个人说明'}
                    {trace.memory.memo && ' · 成员备忘'}
                    {!!trace.memory.clipped?.length &&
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
                {!!trace.clipped?.length && <div>⁕ 仅提供片段</div>}
                {!!trace.missing?.length && <div>未提供 {trace.missing.join('、')}</div>}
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
      </div>
    </article>
  )
}
