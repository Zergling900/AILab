import { windows } from './desktop'
import { useEffect, useRef, useState } from 'react'
import { FileText, FolderOpen, Link2, X } from 'lucide-react'
import { choose, getError, number, size, useLab } from './api'
import { IconButton, Loading } from './bits'
import './import.css'

type Sample = { index: number; author: string; body: string; location: string }
type Source = {
  name: string
  title: string
  format: string
  note: string
  url: string
  records: number
  chars: number
  sample: Sample[]
}
type Preview = { token: string; title: string; existing?: string } & (
  | {
      kind: 'legacy'
      topics: { title: string; records: number; bytes: number; existing?: string }[]
    }
  | { kind: 'content'; sources: Source[] }
)
type Picker = {
  kind: 'files' | 'conversations'
  name: string
  digest?: string
  options: { key: string; title: string; count?: number }[]
}
type Request = {
  thread?: string
  text?: string
  url?: string
  reference?: boolean
  paths?: string[]
  files?: string[]
  choice?: string
  digest?: string
}
const formats = [
  'pdf',
  'docx',
  'md',
  'markdown',
  'txt',
  'rst',
  'tex',
  'csv',
  'tsv',
  'json',
  'jsonl',
  'zip',
  'html',
  'htm',
]

function Review({ preview }: { preview: Preview }) {
  if (preview.kind === 'legacy')
    return (
      <>
        <small>旧课题 · 保留原编号、发言和任务进度。旧文件和模型会话留在原处。</small>
        <div className="intake-topics">
          {preview.topics.map((x, i) => (
            <div key={i}>
              <b>
                {i > 0 ? '↳ ' : ''}
                {x.title}
              </b>
              <small>
                {x.existing ? '已导入' : number(x.records) + ' 条记录 · ' + size(x.bytes)}
              </small>
            </div>
          ))}
        </div>
      </>
    )
  return (
    <div className="intake-sources">
      {preview.sources.map((s, i) => (
        <details className="intake-excerpt" key={i} open={preview.sources.length === 1}>
          <summary>
            <b>{s.name}</b>
            <small>
              {!s.name.endsWith(s.format) && ' · ' + s.format}
              {s.format !== '链接' &&
                ' · ' + number(s.records) + ' 条 · ' + number(s.chars) + ' 字'}
            </small>
          </summary>
          {s.url && (
            <small className="selectable intake-url">
              <Link2 size={13} /> {s.url}
            </small>
          )}
          {s.note && <small>{s.note}</small>}
          {s.format !== '链接' &&
            s.sample.map((m, k) => (
              <div className="intake-line" key={m.index}>
                {k > 0 && m.index > s.sample[k - 1].index + 1 && (
                  <small>··· 中间还有 {number(m.index - s.sample[k - 1].index - 1)} 条 ···</small>
                )}
                <strong>
                  {m.author} {m.location}
                </strong>
                <div className="plain">{m.body}</div>
              </div>
            ))}
        </details>
      ))}
    </div>
  )
}

function Options({
  list,
  selected,
  setSelected,
  disabled,
}: {
  list: Picker
  selected: string[]
  setSelected: (v: string[]) => void
  disabled: boolean
}) {
  const [filter, setFilter] = useState('')
  const [count, show] = useState(80)
  const many = list.kind === 'files'
  const found = list.options.filter((x) =>
    x.title.toLowerCase().includes(filter.trim().toLowerCase()),
  )
  return (
    <>
      <b>{list.name}</b>
      <small>
        {many
          ? '只列出当前层的文档。勾选的文件将组成一个课题。'
          : '选择一段对话创建课题，其他对话留在导出文件里。'}
      </small>
      {list.options.length > 6 && (
        <input
          type="search"
          aria-label="筛选标题"
          placeholder="按标题查找"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value)
            show(80)
          }}
        />
      )}
      <div className="intake-list">
        {found.slice(0, count).map((x) => {
          const on = selected.includes(x.key)
          return (
            <label key={x.key}>
              <input
                type={many ? 'checkbox' : 'radio'}
                name="intake-item"
                checked={on}
                disabled={disabled || (!on && many && selected.length >= 20)}
                onChange={() =>
                  setSelected(
                    !many
                      ? [x.key]
                      : on
                        ? selected.filter((k) => k !== x.key)
                        : [...selected, x.key],
                  )
                }
              />
              <span>{x.title}</span>
              {x.count !== undefined && <small>{number(x.count)} 条</small>}
            </label>
          )
        })}
        {count < found.length && (
          <button type="button" className="text-link" onClick={() => show(count + 80)}>
            显示更多
          </button>
        )}
        {!found.length && <small>没有匹配的标题</small>}
      </div>
      <small>
        共 {number(list.options.length)} {many ? '个文件' : '段对话'} · 已选 {selected.length}
        {many ? ' / 20' : ''}
      </small>
    </>
  )
}

export default function ImportDialog() {
  const { modal, call, change, go, toast } = useLab()
  const dlg = useRef<HTMLDialogElement>(null)
  const pending = useRef<string | null>(null)
  const live = useRef(true)
  const [value, setValue] = useState('')
  const [origin, setOrigin] = useState('')
  const [steps, setSteps] = useState<{ list: Picker; request: Request; selected: string[] }[]>([])
  const step = steps[steps.length - 1]
  const [review, setReview] = useState<Preview>()
  const [title, setTitle] = useState('')
  const [error, warn] = useState('')
  const [busy, setBusy] = useState<'' | 'reading' | 'saving'>('')
  const link = !origin && /^https?:\/\/\S+$/i.test(value.trim()) ? value.trim() : ''
  const thread =
    !origin && /^codex:\/\//i.test(value.trim()) && !/\s/.test(value.trim()) ? value.trim() : ''
  const remote = origin || link
  const canPreview = step ? step.selected.length > 0 : !!value.trim()
  const saving = busy === 'saving'
  const disabled = !!busy || (review ? !review.existing && !title.trim() : !canPreview)
  function forget(token = pending.current) {
    if (token) void call('import.cancel', { token }).catch(() => {})
    pending.current = null
  }
  useEffect(() => {
    live.current = true
    dlg.current?.showModal()
    return () => {
      live.current = false
      forget()
    }
  }, [])
  useEffect(() => {
    const form = dlg.current?.querySelector('.form-body')
    if (form) form.scrollTop = 0
    const input = form?.querySelector<HTMLInputElement | HTMLTextAreaElement>(
      'input:not([type="checkbox"]):not([type="radio"]),textarea',
    )
    input?.focus()
  }, [review, steps.length, origin])
  function close() {
    if (!saving) modal(null)
  }
  function back() {
    warn('')
    if (review) {
      forget()
      setReview(undefined)
    } else setSteps(steps.slice(0, -1))
  }
  async function preview(request: Request) {
    setBusy('reading')
    warn('')
    try {
      if ((request.text?.length || 0) > 450000)
        throw new Error('粘贴的内容较长，请保存成文件后导入。')
      const data = await call<Preview | Picker>('import.preview', request)
      if (!live.current) {
        if ('token' in data) forget(data.token)
        return
      }
      if ('options' in data) {
        setSteps([...steps, { list: data, request, selected: [] }])
      } else {
        pending.current = data.token
        setReview(data)
        setTitle(data.title)
      }
    } catch (e) {
      warn(getError(e))
      if (request.url && !request.reference && !request.text && /^https:\/\//i.test(request.url)) {
        setOrigin(request.url)
        setValue('')
      }
    } finally {
      setBusy('')
    }
  }
  async function pick(directory: boolean) {
    if (busy) return
    try {
      const selected = await choose(directory, !directory, directory ? undefined : formats)
      if (selected && selected.length && live.current)
        await preview({ paths: Array.isArray(selected) ? selected : [selected] })
    } catch (e) {
      warn(getError(e))
    }
  }
  async function next() {
    if (disabled) return
    if (review) {
      setBusy('saving')
      warn('')
      try {
        let id = review.existing
        if (!id) {
          const res = await change<{ id: string }>('import.commit', {
            token: review.token,
            title: title.trim(),
          })
          pending.current = null
          id = res.id
          toast('已导入「' + title.trim() + '」')
        }
        modal(null)
        go(id)
      } catch (e) {
        warn(getError(e))
        setBusy('')
      }
    } else if (step) {
      await preview({
        ...step.request,
        ...(step.list.kind === 'files'
          ? { files: step.selected }
          : { choice: step.selected[0], digest: step.list.digest }),
      })
    } else {
      await preview(
        thread
          ? { thread }
          : link
            ? { url: link }
            : origin
              ? { url: origin, text: value }
              : { text: value },
      )
    }
  }
  return (
    <dialog
      ref={dlg}
      className="intake"
      aria-labelledby="importTitle"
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
          void next()
        }}
      >
        <header>
          <h2 id="importTitle">导入课题</h2>
          {review ? (
            <span>预览</span>
          ) : step ? (
            <span>{step.list.kind === 'files' ? '选择文件' : '选择对话'}</span>
          ) : null}
          <div className="fill" />
          <IconButton label="关闭对话框" disabled={saving} onClick={close}>
            <X />
          </IconButton>
        </header>
        <div className="form-body">
          {review ? (
            <>
              <label>
                课题名称
                <input
                  value={title}
                  maxLength={96}
                  disabled={saving || !!review.existing}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              {review.existing && (
                <p className="intake-existing" role="status">
                  已导入相同内容。可以打开已有课题。
                </p>
              )}
              <Review preview={review} />
            </>
          ) : step ? (
            <Options
              key={steps.length}
              list={step.list}
              selected={step.selected}
              setSelected={(selected) => setSteps([...steps.slice(0, -1), { ...step, selected }])}
              disabled={!!busy}
            />
          ) : (
            <>
              <div className="intake-pick">
                <button
                  type="button"
                  aria-label="选择文件"
                  disabled={!!busy}
                  onClick={() => void pick(false)}
                >
                  <FileText />
                  <span>
                    选择文件<small>文档或对话导出包</small>
                  </span>
                </button>
                <button
                  type="button"
                  aria-label="选择文件夹"
                  disabled={!!busy}
                  onClick={() => void pick(true)}
                >
                  <FolderOpen />
                  <span>
                    选择文件夹<small>研究资料或 AILab2 课题</small>
                  </span>
                </button>
              </div>
              <div className="intake-or">或直接粘贴</div>
              {origin && (
                <div className="intake-link">
                  <Link2 size={15} />
                  <span className="selectable" title={origin}>
                    {origin}
                  </span>
                  <IconButton
                    label="移除来源链接"
                    disabled={!!busy}
                    onClick={() => {
                      setOrigin('')
                      warn('')
                    }}
                  >
                    <X />
                  </IconButton>
                </div>
              )}
              <textarea
                aria-label="对话、分享链接或研究笔记"
                value={value}
                rows={origin ? 4 : 5}
                disabled={!!busy}
                spellCheck={false}
                placeholder={
                  origin
                    ? '在这里粘贴想带入的对话，链接会作为出处保留。'
                    : '粘贴 AI 分享链接、Codex 对话链接、聊天文字或研究笔记…'
                }
                onChange={(e) => {
                  setValue(e.target.value)
                  warn('')
                }}
              />
              {thread ? (
                <small>仅在点击预览后读取本机上与这个链接匹配的 Codex 对话，不联网。</small>
              ) : link ? (
                <small>
                  读取公开分享页时会连接原站，不使用浏览器登录信息。只存链接可跳过联网。
                  {windows &&
                    'Windows 仅读取静态分享页，遇到跳转或动态内容请导入对话文件或粘贴原文。'}
                </small>
              ) : origin ? (
                <small>粘贴的文字和链接会一起保存，不再访问网页。</small>
              ) : (
                <small>
                  支持 PDF、DOCX、Markdown、TXT、HTML、JSON、JSONL 和对话 ZIP
                  等。先预览，再创建课题。
                </small>
              )}
              {remote && /[?#]/.test(remote) && <small>链接中的查询参数和片段会被移除。</small>}
            </>
          )}
          {busy && (
            <div role="status">
              <Loading />
            </div>
          )}
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
        </div>
        <footer>
          <small>{review ? '只读导入 · 不调用模型' : '不调用模型'}</small>
          <div className="fill" />
          {!review && !step && remote && (!origin || !value.trim()) && (
            <button
              type="button"
              className="text-link"
              disabled={!!busy}
              onClick={() => void preview({ url: remote, reference: true })}
            >
              仅保存链接
            </button>
          )}
          <button
            type="button"
            className="secondary"
            disabled={saving || (!!busy && !!step)}
            onClick={review || step ? back : close}
          >
            {review || step ? '返回' : '取消'}
          </button>
          <button type="submit" className="primary" disabled={disabled}>
            {review
              ? review.existing
                ? '打开已有课题'
                : '导入课题'
              : link && !step
                ? '读取分享页'
                : '预览'}
          </button>
        </footer>
      </form>
    </dialog>
  )
}
