import { useEffect, useRef, useState } from 'react'
import { GitBranch, GitMerge, FolderOpen, X } from 'lucide-react'
import {
  category,
  stages,
  choose,
  getError,
  type FullAction,
  type Modal,
  size,
  useLab,
  quit,
  type Topic,
} from './api'
import { IconButton, Loading } from './bits'
import { diffLines } from 'diff'

type Legacy = {
  fingerprint: string
  topics: { title: string; records: number; members: string[]; bytes: number; existing: string | null }[]
  id: string
}
function ChangeView({ item }: { item: FullAction }) {
  const a = item.action
  const actionName: Record<string, string> = {
    task: '新建任务',
    focus: '更新课题说明',
    rename: '课题更名',
    branch: '新建子课题',
    pin: '置顶原文',
    state: '修改任务状态',
    knowledge: '记入现状',
    write: '写入文件',
  }
  return (
    <section className="change-preview">
      <p>
        <b>{actionName[a.op]}</b>　
        {a.path || a.title || (a.task && 'T' + a.task) || (a.id && '#' + a.id) || ''}
      </p>
      {a.category && (
        <p>
          {category[a.category]} · 来源 {a.sources?.map((n) => '#' + n).join(' ') || '#' + item.mid}
        </p>
      )}
      {a.op === 'write' && a.text ? (
        <pre className="diff">
          {diffLines(item.before || '', a.text, { timeout: 80 })?.map((chunk, i) => (
            <span key={i} className={chunk.added ? 'addition' : chunk.removed ? 'removal' : ''}>
              {chunk.value}
            </span>
          )) || a.text}
        </pre>
      ) : (
        <div className="plain">{a.text || a.summary || ''}</div>
      )}
      {a.op === 'state' && <p>目标状态 · {stages[a.state || ''] || a.state}</p>}
      {item.conflict && <p className="warning">当前文件已有新改动，请拒绝旧提议并重新附上文件。</p>}
    </section>
  )
}
export default function Dialog({ value: v }: { value: Modal }) {
  const { b, t, tid, call, modal, change, go, toast, open } = useLab()
  const [name, setName] = useState(v.type === 'edit' && (!v.target || v.target === tid) ? t.title : '')
  const [body, setBody] = useState(
    v.type === 'edit' && (!v.target || v.target === tid) ? t.focus : v.card?.body || v.body || '',
  )
  const [kind, setKind] = useState(v.card?.category || 'question')
  const [sources, setRefs] = useState((v.card?.sources || v.ids || []).map((n) => '#' + n).join(' '))
  const [action, setAction] = useState<FullAction>()
  const [target, targetId] = useState(v.target || b.topics.find((n) => n.id !== v.source)?.id || '')
  const [path, setPath] = useState('')
  const [preview, result] = useState<Legacy>()
  const [error, warn] = useState('')
  const [busy, lock] = useState(false)
  const dlg = useRef<HTMLDialogElement>(null)
  const source = v.source || tid
  const titles = {
    new: v.target ? '新建子课题' : '新建课题',
    edit: '课题设置',
    split: '拆分到子课题',
    link: '调整课题关系',
    import: '导入 AILab2 课题',
    review: '审阅修改',
    card: v.card ? '修订研究记录' : '加入课题现状',
    detail: '查看资料',
    quit: '退出 AILab3？',
    confirm: v.title,
    pay: v.title,
  }
  const from = b.topics.find((n) => n.id === source)
  const to = b.topics.find((n) => n.id === target)
  useEffect(() => {
    dlg.current?.showModal()
    const input = dlg.current?.querySelector('input,textarea') as HTMLInputElement | null
    if (input) {
      input.focus()
      input.select()
    }
    if (v.type === 'review')
      void call<FullAction>('action', { key: v.key })
        .then(setAction)
        .catch((e) => warn(getError(e)))
    if (v.type === 'edit' && v.target && v.target !== tid)
      void call<Topic>('topic', { topic: v.target })
        .then((x) => {
          setName(x.title)
          setBody(x.focus)
        })
        .catch((e) => warn(getError(e)))
  }, [])
  function close() {
    if (!busy) {
      modal(null)
      v.cancel?.()
    }
  }
  async function pick() {
    try {
      const dir = await choose(true)
      if (!dir || typeof dir !== 'string') return
      setPath(dir)
      lock(true)
      warn('')
      result(undefined)
      result(await call<Legacy>('legacy.preview', { path: dir }))
    } catch (e) {
      warn(getError(e))
    } finally {
      lock(false)
    }
  }
  async function save(mode = '') {
    if (busy) return
    lock(true)
    warn('')
    try {
      if (v.type === 'new' || v.type === 'split') {
        const id = await change<string>(
          v.type === 'new' ? 'create' : 'split',
          v.type === 'new'
            ? { title: name, parent: v.target || null, focus: body }
            : { topic: source, title: name, ids: v.ids },
        )
        go(id)
      } else if (v.type === 'edit') {
        await change('edit', { topic: v.target || tid, fields: { title: name, focus: body } })
      } else if (v.type === 'link') {
        await change('link', { topic: source, parent: target, relation: mode })
        if (mode === 'merge') go(target)
        toast(mode === 'merge' ? '已合并。随时可分离，原文件和记录保留。' : '已设为子课题。')
      } else if (v.type === 'import') {
        if (!preview) return
        const r = await change<Legacy>('legacy.import', { path, fingerprint: preview.fingerprint })
        go(r.id)
        toast('已保留旧编号和原文。旧目录未改动。')
      } else if (v.type === 'card') {
        if (sources.trim() && !/^[#\s,，0-9]+$/.test(sources))
          throw new Error('请填写记录编号，例如 #14 #28')
        const ids = sources.match(/\d+/g)?.map(Number) || []
        await change('knowledge.add', { category: kind, body, sources: ids, previous: v.card?.id })
        open('knowledge')
      } else if (v.type === 'review') {
        const summary = await change<string>('decide', { key: v.key, accept: mode !== 'no' })
        toast(summary)
      } else {
        modal(null)
        if (v.type === 'quit') void quit()
        else v.yes?.()
        return
      }
      modal(null)
    } catch (e) {
      warn(getError(e))
    } finally {
      lock(false)
    }
  }
  const enabled =
    !busy &&
    (!(v.type === 'new' || v.type === 'split' || v.type === 'edit') || name.trim()) &&
    (v.type !== 'card' || body.trim()) &&
    (v.type !== 'import' || (preview && !preview.topics.some((x) => x.existing))) &&
    (v.type !== 'review' || (action && !action.conflict))
  return (
    <dialog
      ref={dlg}
      className={v.type === 'review' ? 'wide' : ''}
      aria-labelledby="dialogTitle"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === dlg.current) close()
      }}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (enabled && v.type !== 'link') void save()
        }}
      >
        <header>
          <h2 id="dialogTitle">{titles[v.type]}</h2>
          <div className="fill" />
          <IconButton label="关闭对话框" onClick={close}>
            <X />
          </IconButton>
        </header>
        <div className="form-body">
          {['new', 'edit', 'split'].includes(v.type) && (
            <>
              <label>
                课题名称
                <input
                  value={name}
                  placeholder="输入课题名"
                  maxLength={96}
                  onChange={(e) => setName(e.target.value)}
                />
              </label>
              {v.type !== 'split' ? (
                <label>
                  目标和约束 <small>可选</small>
                  <textarea
                    value={body}
                    rows={5}
                    onChange={(e) => setBody(e.target.value)}
                    maxLength={4000}
                    placeholder="例如，先验证两种解释能否区分，保留不确定性。"
                  />
                </label>
              ) : (
                <p>
                  将引用「{from?.title}」的 {v.ids?.length} 条原文，保留编号，独立开展后续讨论。
                </p>
              )}
            </>
          )}
          {v.type === 'link' && (
            <>
              <p>将「{from?.title}」放到</p>
              <select value={target} onChange={(e) => targetId(e.target.value)}>
                {b.topics
                  .filter((n) => n.id !== source)
                  .map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.title}
                    </option>
                  ))}
              </select>
              <button
                type="button"
                className="option"
                disabled={busy || !to}
                onClick={() => void save('branch')}
              >
                <GitBranch />
                <span>
                  <b>设为子课题</b>
                  <small>只调整归属。讨论与资料保持独立。</small>
                </span>
              </button>
              <button
                type="button"
                className="option"
                disabled={busy || !to}
                onClick={() => void save('merge')}
              >
                <GitMerge />
                <span>
                  <b>合并到「{to?.title}」</b>
                  <small>
                    在目标课题中一起查看和引用发言、状态与任务。保留来源和独立文件夹，可以再次分离。
                  </small>
                </span>
              </button>
              {!to && <small>需要另一个目标课题。</small>}
            </>
          )}
          {v.type === 'card' && (
            <>
              <label>
                类型
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  {Object.entries(category).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                内容
                <textarea
                  value={body}
                  maxLength={1500}
                  rows={6}
                  placeholder="区分可核实结果与待检验假设"
                  onChange={(e) => setBody(e.target.value)}
                />
              </label>
              <label>
                来源记录
                <input value={sources} placeholder="#14 #28" onChange={(e) => setRefs(e.target.value)} />
              </label>
              <small>证据和决定必须关联原文。相关条目可在后续讨论中作为资料使用。</small>
            </>
          )}
          {v.type === 'import' && (
            <>
              <p>选择含有 .ailab2 文件夹的课题根目录。预览和导入均只读旧目录，不调用 AI。</p>
              <button type="button" className="option" onClick={() => void pick()} disabled={busy}>
                <FolderOpen />
                <span>{path || '选择旧课题目录'}</span>
              </button>
              {preview && (
                <div className="stack">
                  {preview.topics.map((x, i) => (
                    <div key={i}>
                      <b>{x.title}</b>
                      <small>
                        {x.existing ? '已导入 · 不可重复导入' : x.records + ' 条记录 · ' + size(x.bytes)}
                      </small>
                    </div>
                  ))}
                </div>
              )}
              <small>
                带入主课题及 Sub
                下的原文、旧编号、发言人和任务进度。文件、密钥、模型会话和旧指令留在原处。
              </small>
            </>
          )}
          {v.type === 'review' && (action ? <ChangeView item={action} /> : !error && <Loading />)}
          {v.type === 'quit' && (
            <p>尚有模型或终端在工作。退出将停止当前进程。想继续运行时，请只关闭窗口。</p>
          )}
          {(v.type === 'pay' || v.type === 'confirm') && <p>{v.body}</p>}
          {busy && <Loading />}
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
        </div>
        <footer>
          <button type="button" className="secondary" disabled={busy} onClick={close}>
            取消
          </button>
          {v.type === 'review' && (
            <button
              type="button"
              className="secondary"
              disabled={!action || busy}
              onClick={() => void save('no')}
            >
              拒绝
            </button>
          )}
          {v.type !== 'link' && (
            <button type="submit" className="primary" disabled={!enabled}>
              {
                {
                  new: '创建',
                  edit: '保存',
                  split: '创建子课题',
                  import: '导入副本',
                  card: '保存',
                  review: '接受修改',
                  quit: '停止并退出',
                  pay: '确认发送',
                  confirm: '确认',
                  detail: '关闭',
                }[v.type]
              }
            </button>
          )}
        </footer>
      </form>
    </dialog>
  )
}
