import { PluginGuide } from './PluginGuide'
import { MessageBody } from './MessageView'
import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  Check,
  ChevronRight,
  Circle,
  History,
  Palette,
  Pencil,
  Pin,
  Plus,
} from 'lucide-react'
import {
  useLab,
  type Panel,
  type Card,
  type Task,
  type Page,
  type Extension,
  type Message,
  fmtTime,
  fmtDate,
  stages,
  category,
  choose,
} from './api'
import { PanelHeader, IconButton, Blank, Loading } from './bits'
import { Files } from './Files'
import { MemoryPanel } from './Memory'
import Progress from './Progress'
import { Account, General, Members } from './Settings'

const chunk = 48
// Keep the body of a long-running project out of the main window's refresh path.
function useRows<R extends { id: number }>(
  method: string,
  version: number,
  active: boolean,
  category = '',
) {
  const { call, fail } = useLab()
  const [rows, set] = useState<R[]>([])
  const [before, page] = useState<number[]>([])
  const [loading, fetching] = useState(true)
  useEffect(() => {
    let live = true
    fetching(true)
    void call<R[]>(method, { active, category, before: before.at(-1), limit: chunk + 1 })
      .then((result) => {
        if (live) set(result)
      })
      .catch((e) => {
        if (live) {
          set([])
          fail(e)
        }
      })
      .finally(() => {
        if (live) fetching(false)
      })
    return () => {
      live = false
    }
  }, [method, active, category, version, before])
  const paging =
    before.length > 0 || rows.length > chunk ? (
      <div className="line">
        {before.length > 0 && (
          <button className="text-link" disabled={loading} onClick={() => page((a) => a.slice(0, -1))}>
            较新条目
          </button>
        )}
        <div className="fill" />
        {rows.length > chunk && (
          <button
            className="text-link"
            disabled={loading}
            onClick={() => page((a) => [...a, rows[chunk - 1].id])}
          >
            较早条目
          </button>
        )}
      </div>
    ) : null
  return { items: rows.slice(0, chunk), loading, paging, first: () => page([]) }
}

function Tasks({ version }: { version: number }) {
  const { change, fail, go } = useLab()
  const [text, set] = useState('')
  const [done, show] = useState(false)
  const { items: list, first, loading, paging } = useRows<Task>('task.list', version, !done)
  return (
    <>
      <form
        className="line"
        onSubmit={(e) => {
          e.preventDefault()
          if (text.trim())
            void change('task.add', { title: text })
              .then(() => {
                set('')
                first()
              })
              .catch(fail)
        }}
      >
        <input
          placeholder="添加待办任务，回车保存"
          maxLength={250}
          value={text}
          onChange={(e) => set(e.target.value)}
        />
        <button type="submit" className="square" aria-label="添加任务">
          <Plus />
        </button>
      </form>
      <div className="subhead">
        {done ? '全部任务' : '待办任务'}
        <div className="fill" />
        <button
          onClick={() => {
            first()
            show(!done)
          }}
        >
          {done ? '隐藏已完成' : '显示已完成'}
        </button>
      </div>
      {loading && <Loading />}
      {!loading && !list.length && <Blank>需要时再记一条待办。日常委托直接在对话里说即可。</Blank>}
      {!loading &&
        list.map((x) => (
          <div key={x.id} className="tool-card">
            <div className="line">
              <button
                className={'task-check ' + (x.state === 'done' ? 'checked' : '')}
                title="切换完成状态"
                onClick={() =>
                  void change('task.state', {
                    topic: x.topic,
                    id: x.id,
                    state: x.state === 'done' ? 'open' : 'done',
                  }).catch(fail)
                }
              >
                {x.state === 'done' ? <Check /> : <Circle />}
              </button>
              <small>T{x.id}</small>
              <div className="fill" />
              <select
                className="compact"
                value={x.state}
                onChange={(e) =>
                  void change('task.state', {
                    topic: x.topic,
                    id: x.id,
                    state: e.target.value,
                  }).catch(fail)
                }
              >
                {Object.entries(stages).map(([v, k]) => (
                  <option key={v} value={v}>
                    {k}
                  </option>
                ))}
              </select>
            </div>
            <p className={x.state === 'done' ? 'strike' : ''}>{x.title}</p>
            {x.summary && <small>{x.summary}</small>}
            {x.source && (
              <button className="text-link" onClick={() => go(x.topic, x.source!)}>
                查看原文 #{x.source}
              </button>
            )}
          </div>
        ))}
      {paging}
    </>
  )
}
function Knowledge({ version }: { version: number }) {
  const { t, modal, call, go, change, fail, draft } = useLab()
  const [old, show] = useState(false)
  const [filter, select] = useState('')
  const { items, first, loading, paging } = useRows<Card>('knowledge.list', version, !old, filter)
  return (
    <>
      <div className="subhead">
        目标和约束
        <div className="fill" />
        <IconButton label="编辑课题" onClick={() => modal({ type: 'edit' })}>
          <Pencil />
        </IconButton>
      </div>
      <div className="plain">
        {t.focus || <small>尚未设定。可在对话里说明研究目标并请成员记录。</small>}
      </div>
      <MemoryPanel version={version} />
      {t.pins.length > 0 && (
        <>
          <div className="subhead">置顶原文</div>
          {t.pins.map((p) => (
            <button key={p.id} className="pin-row" onClick={() => go(t.id, p.id)}>
              <Pin size={13} /> #{p.id}　{p.body}
            </button>
          ))}
        </>
      )}
      <div className="subhead">
        <select
          className="compact"
          value={filter}
          onChange={(e) => {
            first()
            select(e.target.value)
          }}
        >
          <option value="">全部类型</option>
          {Object.entries(category).map(([x, k]) => (
            <option key={x} value={x}>
              {k}
            </option>
          ))}
        </select>
        <div className="fill" />
        <IconButton
          label="历史版本"
          active={old}
          onClick={() => {
            first()
            show(!old)
          }}
        >
          <History />
        </IconButton>
        <IconButton label="新建状态记录" onClick={() => modal({ type: 'card' })}>
          <Plus />
        </IconButton>
      </div>
      {loading && <Loading />}
      {!loading && !items.length && (
        <Blank>
          {filter
            ? '没有这类条目。'
            : old
              ? '暂无历史版本。'
              : '将重要发言保存为问题、假设、证据、异议或决定，后续讨论可以引用。'}
        </Blank>
      )}
      {!loading &&
        items.map((c) => (
          <div key={c.id} className="tool-card">
            <div className="line">
              <span className={'tag ' + c.category}>{category[c.category]}</span>
              <small>
                K{c.id}
                {c.previous ? ' · 修订 K' + c.previous : ''}
              </small>
              <div className="fill" />
              {c.active && c.topic === t.id ? (
                <>
                  <IconButton label="修订" onClick={() => modal({ type: 'card', card: c })}>
                    <Pencil />
                  </IconButton>
                  <IconButton
                    label="移入历史"
                    onClick={() =>
                      modal({
                        type: 'confirm',
                        title: '不再使用 K' + c.id + '？',
                        body: '原文和旧版本继续保留在历史中。',
                        yes: () => void change('knowledge.retire', { id: c.id }).catch(fail),
                      })
                    }
                  >
                    <History />
                  </IconButton>
                </>
              ) : null}
            </div>
            <MessageBody value={c.body} plain />
            {c.sources.map((n) => (
              <button
                key={n}
                className="text-link"
                onClick={() =>
                  void call<string>('knowledge.source', { topic: c.topic, id: c.id, mid: n })
                    .then((id) => go(id, n))
                    .catch(fail)
                }
              >
                #{n}　
              </button>
            ))}
          </div>
        ))}
      {paging}
      {!old && (
        <button
          className="secondary full"
          onClick={() =>
            draft(
              '请检查本课题的已有资料，给出值得长期保留的少量问题、证据与异议，用 knowledge 工作台动作提议，逐条注明实际 #记录号，等我确认。',
            )
          }
        >
          起草整理请求
        </button>
      )}
    </>
  )
}
function Search() {
  const { b, t, call, go, fail } = useLab()
  const [text, set] = useState('')
  const [page, results] = useState<Page>()
  const q = text.trim()
  useEffect(() => {
    let live = true
    results(undefined)
    const timer = setTimeout(() => {
      if (q)
        void call<Page>('messages', { search: q, limit: 25 })
          .then((p) => {
            if (live) results(p)
          })
          .catch(fail)
    }, 200)
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [q, t.id])
  const nodes = b.topics.filter((x) => x.title.toLowerCase().includes(q.toLowerCase()))
  function snippet(r: Message) {
    const pos = r.body.toLocaleLowerCase().indexOf(q.toLocaleLowerCase())
    return (pos > 42 ? '…' : '') + r.body.slice(Math.max(0, pos - 42), Math.max(140, pos + 100))
  }
  return (
    <>
      <input
        autoFocus
        type="search"
        placeholder="课题名、原文或 #编号"
        aria-label="搜索"
        value={text}
        onChange={(e) => set(e.target.value)}
      />
      {nodes.length > 0 && <div className="subhead">课题</div>}
      {nodes.map((n) => (
        <button key={n.id} className="list-btn" onClick={() => go(n.id)}>
          {n.title}
          <ChevronRight size={14} />
        </button>
      ))}
      {q && (
        <>
          <div className="subhead">当前课题 · 原文</div>
          {page ? (
            <>
              {!page.messages.length && <Blank>未找到相关原文。</Blank>}
              {page.messages
                .slice()
                .reverse()
                .map((m) => (
                  <button key={m.id} className="result" onClick={() => go(t.id, m.id)}>
                    <small>
                      #{m.id}　{m.author} · {fmtDate(m.ts)}
                    </small>
                    <span>{snippet(m)}</span>
                  </button>
                ))}
              {page.more && (
                <button
                  className="text-link"
                  onClick={() =>
                    void call<Page>('messages', {
                      search: q,
                      limit: 25,
                      before: page.messages[0].id,
                    })
                      .then(results)
                      .catch(fail)
                  }
                >
                  更早的匹配
                </button>
              )}
            </>
          ) : (
            <Loading />
          )}
        </>
      )}
    </>
  )
}
function Extensions() {
  const { b, call, change, draft, modal, toast, fail, open } = useLab()
  async function install() {
    try {
      const p = await choose(false, false, ['json'])
      if (typeof p !== 'string') return
      const manifest = await call<Extension | import('./appearance').Palette>('plugin.preview', {
        path: p,
      })
      if ('schema' in manifest) {
        modal({ type: 'theme', incoming: manifest })
        return
      }
      const current = b.plugins.find((x) => x.id === manifest.id)
      modal({
        type: 'confirm',
        title: (current ? '更新' : '安装') + '「' + manifest.name + '」',
        body:
          manifest.description +
          '\n版本 ' +
          manifest.version +
          ' · ' +
          manifest.entries.map((e) => e.label).join('、') +
          '\n此类插件可展示文字、预填输入框、添加待办，无网络或终端权限。',
        yes: () =>
          void change('plugin.install', { manifest })
            .then(() => toast('已安装，可直接使用。'))
            .catch(fail),
      })
    } catch (e) {
      fail(e)
    }
  }
  return (
    <>
      <button className="secondary full" onClick={() => void install()}>
        <Plus size={15} />
        安装本地扩展
      </button>
      <p className="muted">扩展只在您选择时使用。对话模板会先填入输入框。</p>
      <button className="list-btn" onClick={() => modal({ type: 'theme' })}>
        <Palette size={16} /> 视觉主题 <div className="fill" />
        <ChevronRight size={15} />
      </button>
      <PluginGuide />
      {b.plugins.map((x) => (
        <div className="tool-card" key={x.id}>
          <div className="line">
            <b>{x.name}</b>
            <small>{x.version}</small>
          </div>
          <p>{x.error || x.description}</p>
          {x.entries?.map((e, i) =>
            e.kind === 'panel' ? (
              <section key={i}>
                <b>{e.label}</b>
                <div className="plain">{e.text}</div>
              </section>
            ) : (
              <button
                key={i}
                className="list-btn"
                onClick={() => {
                  if (e.kind === 'task')
                    void change('task.add', { title: e.text })
                      .then(() => open('tasks'))
                      .catch(fail)
                  else draft(e.text, e.kind === 'note')
                }}
              >
                {e.label}
                <ArrowUpRight size={14} />
              </button>
            ),
          )}
        </div>
      ))}
    </>
  )
}
function Review() {
  const { t, modal, go } = useLab()
  return (
    <>
      {!t.approvals.length && <Blank>暂无修改建议。</Blank>}
      {t.approvals.map((a) => (
        <button
          className="result"
          key={a.id}
          onClick={() =>
            a.status === 'pending' ? modal({ type: 'review', key: a.id }) : go(t.id, a.mid)
          }
        >
          <small>
            来自 #{a.mid} · {fmtDate(a.ts)} {fmtTime(a.ts)}
          </small>
          <span>{a.result || '查看修改建议'}</span>
        </button>
      ))}
    </>
  )
}
export default function Drawer({
  type,
  version,
  dirty,
}: {
  type: Panel
  version: number
  dirty: (v: boolean) => void
}) {
  const { open } = useLab()
  if (type === 'files') return <Files dirty={dirty} />
  return (
    <>
      <PanelHeader
        title={type}
        back={type === 'tasks' || type === 'knowledge' ? () => open('progress') : undefined}
      />
      <div className="tool-body">
        {type === 'progress' ? (
          <Progress version={version} />
        ) : type === 'tasks' ? (
          <Tasks version={version} />
        ) : type === 'knowledge' ? (
          <Knowledge version={version} />
        ) : type === 'members' ? (
          <Members />
        ) : type === 'search' ? (
          <Search />
        ) : type === 'usage' ? (
          <Account version={version} />
        ) : type === 'settings' ? (
          <General />
        ) : type === 'plugins' ? (
          <Extensions />
        ) : type === 'review' ? (
          <Review />
        ) : null}
      </div>
    </>
  )
}
