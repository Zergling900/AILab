import { useEffect, useRef, useState } from 'react'
import { ChevronRight, BookOpen, NotebookPen, X } from 'lucide-react'
import { useLab, fmtTime, fmtDate, getError } from './api'
import { IconButton, Loading } from './bits'
import './memory.css'

type Receipt = {
  id: string
  version: number | null
  memo: number
  stamp: number | null
  held: boolean
}
type Status = { version: number; members: Receipt[] }
type Item = { body: string; version: number; stamp: number; scope?: string; held?: boolean }

export function MemoryPanel({ version }: { version: number }) {
  const { call, t, modal } = useLab()
  const [state, load] = useState<Status>()
  const [open, show] = useState(false)
  const [error, warn] = useState('')
  useEffect(() => {
    let live = true
    void call<Status>('memory.status')
      .then((s) => {
        if (live) {
          if (!Array.isArray(s?.members)) throw new Error('研究记忆状态不可用。')
          load(s)
          warn('')
        }
      })
      .catch((e) => {
        if (live) warn(getError(e))
      })
    return () => {
      live = false
    }
  }, [t.id, version])
  if (error) return <small className="warning">{error}</small>
  if (!state) return null
  const byId = new Map(state.members.map((m) => [m.id, m]))
  const pending = t.members.filter((m) => {
    const r = byId.get(m.id)
    return m.enabled && r && r.version !== null && r.version < state.version
  }).length
  return (
    <section className="memory-panel">
      <button className="memory-toggle" aria-expanded={open} onClick={() => show(!open)}>
        <BookOpen size={15} />
        <b>研究记忆</b>
        <span className="memory-version">v{state.version}</span>
        <span className="fill" />
        <small>{pending ? pending + ' 位待补发' : '成员备忘'}</small>
        <ChevronRight size={15} />
      </button>
      {open && (
        <div className="memory-roster">
          <small>课题现状与任务按版本递交。成员下次发言时接收更新，优先补发修订、异议和决定。</small>
          {t.members.map((m) => {
            const r = byId.get(m.id)
            if (!r) return null
            const lag = r.version !== null && r.version < state.version
            return (
              <button
                key={m.id}
                className="memory-person"
                aria-label={m.name + ' 的成员备忘'}
                title={
                  r.stamp ? '上次递交 ' + fmtDate(r.stamp) + ' ' + fmtTime(r.stamp) : '首次发言时按需载入'
                }
                onClick={() => modal({ type: 'memory', target: m.id })}
              >
                <span className="memory-person-name">{m.name}</span>
                {r.held ? (
                  <small className="memory-wait">暂缓备忘</small>
                ) : (
                  r.memo > 0 && <NotebookPen size={13} />
                )}
                <span className="fill" />
                <small className={lag && m.enabled ? 'memory-wait' : ''}>
                  {!m.enabled
                    ? '停用'
                    : r.version === null
                      ? '首次发言时载入'
                      : lag
                        ? '已递交至 v' + r.version
                        : '已递交 v' + r.version}
                </small>
                <ChevronRight size={13} />
              </button>
            )
          })}
          <small>版本记录递交进度。首次载入只选相关内容。点成员名查看该成员的备忘。</small>
        </div>
      )}
    </section>
  )
}

export default function MemoryDialog({ member }: { member?: string }) {
  const { call, change, t, modal, toast } = useLab()
  const who = t.members.find((m) => m.id === member)
  const key = member ? 'memory.memo' : 'memory.profile'
  const title = member ? (who?.name || '成员') + ' 的成员备忘' : '个人说明'
  const max = member ? 480 : 320
  const [item, load] = useState<Item>()
  const [text, write] = useState('')
  const [error, warn] = useState('')
  const [busy, lock] = useState(false)
  const [confirm, ask] = useState(false)
  const dlg = useRef<HTMLDialogElement>(null)
  const area = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    let live = true
    dlg.current?.showModal()
    void call<Item>(key, member ? { member } : {})
      .then((s) => {
        if (live) {
          if (typeof s?.body !== 'string') throw new Error('无法读取记忆。')
          load(s)
          write(s.body)
        }
      })
      .catch((e) => {
        if (live) warn(getError(e))
      })
    return () => {
      live = false
    }
  }, [t.id, member])
  useEffect(() => {
    if (item) area.current?.focus()
  }, [item])
  const dirty = !!item && item.body !== text.trim()
  function close() {
    if (busy) return
    if (dirty && !confirm) {
      ask(true)
      return
    }
    modal(null)
  }
  async function save() {
    if (!item || busy || (!dirty && !item.held)) return
    lock(true)
    warn('')
    try {
      await change(key + '.save', {
        body: text.trim(),
        version: item.version,
        ...(member ? { member, scope: item.scope } : {}),
      })
      toast(text.trim() ? '已保存，下次发言时载入。' : '已清空，下次发言使用新会话。')
      modal(null)
    } catch (e) {
      warn(getError(e))
      lock(false)
    }
  }
  return (
    <dialog
      ref={dlg}
      aria-labelledby="memoryTitle"
      className="memory-dialog"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void save()
        }}
      >
        <header>
          <h2 id="memoryTitle">{title}</h2>
          <div className="fill" />
          <IconButton label="关闭对话框" disabled={busy} onClick={close}>
            <X />
          </IconButton>
        </header>
        <div className="form-body">
          <p className="memory-help">
            {member
              ? '仅在本课题发给这位成员。可保留待核线索、备选解释或下一步。公开回答仍可能提及相关内容。'
              : '可留空。填写后，所有课题都会在您调用成员时把这段说明发给所选模型。仅写愿意共享的研究背景和偏好。'}
          </p>
          {item?.held && <p className="warning">课题范围已变化，这份备忘已暂停发送。请核对后再启用。</p>}
          {item ? (
            <>
              <textarea
                ref={area}
                rows={6}
                aria-label={title}
                value={text}
                maxLength={max}
                disabled={busy}
                placeholder={
                  member
                    ? '例如，下一次优先检查样品温度是否匹配。'
                    : '例如，我研究等离子体与材料的相互作用。请把测量结果与假设分开。'
                }
                onChange={(e) => {
                  write(e.target.value)
                  ask(false)
                }}
              />
              <div className="line">
                <small>
                  {item.stamp
                    ? '上次更新 ' + fmtDate(item.stamp) + ' ' + fmtTime(item.stamp)
                    : '尚未填写'}
                </small>
                <span className="fill" />
                <small>
                  {text.length} / {max}
                </small>
              </div>
              <small className="memory-hint">
                {member
                  ? '可以在对话中请这位成员提议更新自己的备忘，经您确认后保存。'
                  : '此处只管理工作台附加的说明。客户端可能另有跨对话记忆。更新后从新会话载入。'}
                清空后保存即可停止发送。
              </small>
              {member && item.body && !dirty && !item.held && (
                <button
                  className="text-link"
                  type="button"
                  disabled={busy}
                  onClick={() => modal({ type: 'card', body: item.body, category: 'hypothesis' })}
                >
                  以此起草公共假设…
                </button>
              )}
            </>
          ) : (
            !error && <Loading />
          )}
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
          {confirm && (
            <p role="alert" className="warning">
              有未保存的编辑。放弃后将保留上次保存的内容。
            </p>
          )}
        </div>
        <footer>
          <button className="secondary" type="button" disabled={busy} onClick={close}>
            {confirm ? '放弃编辑' : '取消'}
          </button>
          <button className="primary" disabled={!item || busy || (!dirty && !item.held)} type="submit">
            {!text.trim() && item?.body ? '清空并保存' : item?.held ? '确认并启用' : '保存'}
          </button>
        </footer>
      </form>
    </dialog>
  )
}
