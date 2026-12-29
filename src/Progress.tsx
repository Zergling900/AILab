import { useEffect, useState } from 'react'
import { BookOpen, ChevronRight, ListTodo, Quote } from 'lucide-react'
import { category, fmtDate, fmtTime, getError, useLab, type Card } from './api'
import { Blank, Loading } from './bits'
import { MemoryPanel } from './Memory'
import { MessageBody } from './MessageView'

type Excerpt = { id: number; body: string; ts: number }
interface View {
  guide?: number | null
  request: (Excerpt & { batch?: string; lead?: string }) | null
  replies: (Excerpt & { kind: string; author: string; part?: string })[]
  records: Card[]
}

function excerpt(s: string) {
  const chars = Array.from(s)
  return chars.length > 220 ? chars.slice(0, 220).join('') + '…' : s
}

function speaker(r: View['replies'][number]) {
  const status =
    r.kind === 'error' ? '未能完成' : r.kind === 'skip' ? '跳过' : r.part === 'lead' ? '主答' : ''
  return status ? r.author + ' · ' + status : r.author
}

export default function Progress({ version }: { version: number }) {
  const { t, job, call, go, draft, fail, open } = useLab()
  const [view, setView] = useState<View>()
  const [error, warn] = useState('')
  useEffect(() => {
    let active = true
    void call<View>('progress')
      .then((v) => {
        if (!active) return
        setView(v)
        warn('')
      })
      .catch((e) => {
        if (active) warn(getError(e))
      })
    return () => {
      active = false
    }
  }, [t.id, version])
  const request = view?.request
  const current = job && job.batch === request?.batch
  const last =
    view?.replies.find((r) => r.kind === 'answer' && r.part === 'lead') ||
    view?.replies.find((r) => r.kind === 'answer')
  const primary = last || view?.replies[0]
  const target = last || request
  const pending = t.approvals.filter((a) => a.status === 'pending').length
  function link(m: Excerpt, label: string) {
    return (
      <button
        key={m.id}
        className="exchange-entry"
        onClick={() => go(t.id, m.id)}
        title="回到对话原文"
      >
        <span>
          <strong>{label}</strong>
          <time>
            {fmtDate(m.ts)} {fmtTime(m.ts)}
          </time>
        </span>
        <MessageBody value={excerpt(m.body)} plain />
      </button>
    )
  }
  return (
    <div className="progress-body">
      {pending > 0 && (
        <button className="progress-pending" onClick={() => open('review')}>
          有修改等您确认
          <ChevronRight size={14} />
        </button>
      )}
      {t.focus && (
        <section>
          <div className="subhead">研究目标</div>
          <MessageBody value={excerpt(t.focus)} plain />
        </section>
      )}
      {error ? (
        <small className="warning">{error}</small>
      ) : !view ? (
        <Loading />
      ) : (
        <>
          {view.guide && (
            <button className="text-link continue-link" onClick={() => go(t.id, view.guide!)}>
              <BookOpen size={14} /> 回到研究导航
            </button>
          )}
          {request ? (
            <section>
              <div className="subhead">最近一次委托</div>
              {link(request, '我')}
              {primary && link(primary, speaker(primary))}
              {view.replies.length > 1 && (
                <div className="exchange-links">
                  {view.replies
                    .filter((r) => r !== primary)
                    .map((r) => (
                      <button
                        key={r.id}
                        className="text-link"
                        title={'查看原文 #' + r.id}
                        onClick={() => go(t.id, r.id)}
                      >
                        {speaker(r)}
                      </button>
                    ))}
                </div>
              )}
              {current ? (
                <small className="muted">
                  {job.phase === 'advice'
                    ? '正在独立核对…'
                    : job.phase === 'lead'
                      ? '正在汇总…'
                      : '正在回复…'}
                </small>
              ) : (
                request.batch &&
                !view.replies.length && (
                  <small className="muted">
                    {request.lead ? '这次没有收到主答。' : '这次没有收到回复。'}
                  </small>
                )
              )}
              {target && !current && (
                <button
                  className="text-link continue-link"
                  onClick={() => draft('#' + target.id + ' ')}
                >
                  <Quote size={13} />
                  接着问
                </button>
              )}
            </section>
          ) : (
            !view.guide &&
            !view.records.length && (
              <Blank>直接在对话里说想做什么。这里会留下最近的委托和答复，点开就能回到原文。</Blank>
            )
          )}
          {view.records.length > 0 && (
            <section>
              <div className="subhead">已记录的要点</div>
              {view.records.map((card) => (
                <div className="progress-record" key={card.id}>
                  <span className={'tag ' + card.category}>{category[card.category]}</span>
                  {t.id !== card.topic && <small> 合并课题</small>}
                  <MessageBody value={excerpt(card.body)} plain />
                  {card.sources.map((mid) => (
                    <button
                      key={mid}
                      className="text-link"
                      title="回到原始依据"
                      onClick={() =>
                        void call<string>('knowledge.source', {
                          topic: card.topic,
                          id: card.id,
                          mid,
                        })
                          .then((id) => go(id, mid))
                          .catch(fail)
                      }
                    >
                      原文 #{mid}
                    </button>
                  ))}
                </div>
              ))}
            </section>
          )}
        </>
      )}
      <nav className="progress-nav">
        <button onClick={() => open('knowledge')}>
          <BookOpen size={15} />
          研究记录
          <span className="fill" />
          <ChevronRight size={14} />
        </button>
        <button onClick={() => open('tasks')}>
          <ListTodo size={15} />
          待办清单
          <span className="fill" />
          <ChevronRight size={14} />
        </button>
      </nav>
      <MemoryPanel version={version} />
    </div>
  )
}
