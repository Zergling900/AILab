import { fileManager, shortcut } from './desktop'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { fileAction, filePlace, saveFilePlace } from './resume'
import {
  FileText,
  FolderOpen,
  History,
  Orbit,
  Paperclip,
  Plus,
  Save,
  Upload,
  RotateCw,
} from 'lucide-react'
import { choose, type FileRow, size, useLab, fmtDate, fmtTime } from './api'
import { Blank, IconButton, PanelHeader, Loading } from './bits'
type FileView = { text: string | null; hash: string; versions: { id: number; ts: number }[] }
export function Files({ dirty }: { dirty: (v: boolean) => void }) {
  const { b, t, call, toast, fail, attach, preview, modal } = useLab()
  const [files, list] = useState<FileRow[]>()
  const [name, path] = useState('')
  const [text, edit] = useState('')
  const [info, view] = useState<FileView>()
  const [newFile, create] = useState(false)
  const [pending, wait] = useState(false)
  const [stale, conflict] = useState(false)
  const [history, show] = useState(false)
  const [query, search] = useState('')
  const changed = !!info && (info.text || '') !== text
  const mounted = useRef(true)
  const editor = useRef<HTMLTextAreaElement>(null)
  const readyToRestore = useRef<ReturnType<typeof filePlace>>(undefined)
  const request = useRef(0)
  function markFile() {
    const el = editor.current
    if (!el || !name) return
    saveFilePlace(b, t.id, {
      path: name,
      head: el.selectionStart,
      top: Math.max(0, el.scrollTop),
      left: Math.max(0, el.scrollLeft),
    })
  }
  useLayoutEffect(() => {
    const el = editor.current
    if (!el || !name) return
    const saved = readyToRestore.current
    readyToRestore.current = undefined
    if (saved?.path === name) {
      const at = Math.min(saved.head, el.value.length)
      el.setSelectionRange(at, at)
      el.scrollTop = saved.top
      el.scrollLeft = saved.left
    }
    markFile()
  }, [name])
  const key = (s: string) => 'file-' + t.id + '-' + s
  useEffect(() => {
    mounted.current = true
    const seq = ++request.current
    void call<FileRow[]>('files')
      .then((rows) => {
        if (seq !== request.current || !mounted.current) return
        list(rows)
        const saved = filePlace(b, t.id, rows)
        if (saved) {
          readyToRestore.current = saved
          void load(saved.path)
        }
      })
      .catch(fail)
    return () => {
      ++request.current
      mounted.current = false
    }
  }, [])
  function refresh() {
    void call<FileRow[]>('files').then(list).catch(fail)
  }
  async function load(file: string) {
    const seq = ++request.current
    wait(true)
    try {
      const data = await call<FileView>('file.read', { path: file })
      if (!mounted.current || seq !== request.current) return
      path(file)
      view(data)
      show(false)
      create(false)
      const body = data.text || ''
      let saved: { base: string; text: string } | undefined
      try {
        const v = JSON.parse(localStorage.getItem(key(file)) || 'null')
        if (v && typeof v.text === 'string') saved = v
      } catch {
        toast('无法读取本机草稿，已打开磁盘版本。')
        edit(body)
        conflict(false)
        dirty(false)
        return
      }
      const altered = saved && saved.text !== body
      conflict(!!altered && saved?.base !== data.hash)
      if (saved && altered) {
        edit(saved.text)
        dirty(true)
        toast('已恢复未保存的本机草稿。')
      } else {
        edit(body)
        dirty(false)
        localStorage.removeItem(key(file))
      }
    } catch (e) {
      fail(e)
    } finally {
      if (mounted.current && seq === request.current) wait(false)
    }
  }
  function update(s: string) {
    edit(s)
    dirty(s !== (info?.text || ''))
    try {
      if (s !== (info?.text || ''))
        localStorage.setItem(
          key(name),
          JSON.stringify({ text: s, base: stale ? 'stale' : info?.hash }),
        )
      else {
        localStorage.removeItem(key(name))
        conflict(false)
      }
    } catch {
      window.dispatchEvent(new Event('draft-storage-failed'))
      toast('草稿存储已满，请立即保存。')
    }
  }
  async function save() {
    if (!info || pending || !changed || stale) return
    wait(true)
    try {
      const digest = await call<string>('file.write', { path: name, text, hash: info.hash })
      localStorage.removeItem(key(name))
      dirty(false)
      view({ ...info, text, hash: digest })
      toast('已保存 ' + name)
      refresh()
      await load(name)
    } catch (e) {
      fail(e)
    } finally {
      wait(false)
    }
  }
  useEffect(() => {
    const fn = (e: KeyboardEvent) => {
      if (info && e.key === 's' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault()
        void save()
      }
    }
    window.addEventListener('keydown', fn)
    return () => window.removeEventListener('keydown', fn)
  }, [info, text, pending, stale])
  function back() {
    saveFilePlace(b, t.id)
    dirty(false)
    view(undefined)
    create(false)
    path('')
    edit('')
    show(false)
    refresh()
  }
  async function add() {
    try {
      const paths = await choose(false, true)
      if (!paths) return
      wait(true)
      const files = await call<FileRow[]>('files.import', {
        paths: Array.isArray(paths) ? paths : [paths],
      })
      toast('已复制 ' + files.length + ' 个文件到课题。未发送给模型。')
      refresh()
    } catch (e) {
      fail(e)
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <PanelHeader
        title="files"
        back={info || newFile ? back : undefined}
        extra={
          info ? (
            <>
              <IconButton label="历史版本" active={history} onClick={() => show(!history)}>
                <History />
              </IconButton>
              <IconButton
                label="加入本轮对话"
                disabled={changed || info.text === null}
                onClick={() => {
                  attach(name)
                  toast('已加入本轮，将在发送时分享文本。')
                }}
              >
                <Paperclip />
              </IconButton>
              <IconButton
                label={'保存 ' + shortcut('S')}
                disabled={pending || !changed || stale}
                onClick={() => void save()}
              >
                <Save />
              </IconButton>
            </>
          ) : (
            <>
              <IconButton label="刷新" onClick={refresh}>
                <RotateCw />
              </IconButton>
              <IconButton
                label={'在' + fileManager + '中打开课题'}
                onClick={() => void call('reveal').catch(fail)}
              >
                <FolderOpen />
              </IconButton>
              <IconButton label="复制文件到课题" onClick={() => void add()}>
                <Upload />
              </IconButton>
              <IconButton
                label="新建文本文件"
                onClick={() => {
                  create(true)
                  path('')
                }}
              >
                <Plus />
              </IconButton>
            </>
          )
        }
      />
      {info ? (
        <>
          <div className="file-path" title={name}>
            {name} {changed ? ' · 未保存' : ''}
          </div>
          {history && (
            <div className="versions">
              {!info.versions.length && <Blank>首次保存后再次修改将保留先前版本。</Blank>}
              {info.versions.map((v) => (
                <button
                  className="list-btn"
                  key={v.id}
                  onClick={() =>
                    void call<string>('file.version', { path: name, id: v.id })
                      .then((x) => {
                        update(x)
                        show(false)
                        toast('旧版本已载入草稿，保存后才会生效。')
                      })
                      .catch(fail)
                  }
                >
                  <History size={13} />
                  {fmtDate(v.ts)} {fmtTime(v.ts)} · 载入版本 {v.id}
                </button>
              ))}
            </div>
          )}
          {stale && (
            <div role="alert" className="warning">
              磁盘版本已变化，已阻止覆盖。请先拷贝草稿，再点下方「重读磁盘文件」后合并。
            </div>
          )}
          <textarea
            className="editor"
            ref={editor}
            onSelect={markFile}
            onKeyUp={markFile}
            onScroll={markFile}
            value={text}
            disabled={pending}
            spellCheck={false}
            aria-label="编辑课题文件"
            onChange={(e) => update(e.target.value)}
          />
          <div className="editor-footer">
            {text.length.toLocaleString()} 字<span className="fill" />
            {changed && (
              <button
                onClick={() =>
                  modal({
                    type: 'confirm',
                    title: '还原本次草稿？',
                    body: '重新显示磁盘上的内容。',
                    yes: () =>
                      void call<FileView>('file.read', { path: name })
                        .then((x) => {
                          localStorage.removeItem(key(name))
                          edit(x.text || '')
                          view(x)
                          conflict(false)
                          dirty(false)
                        })
                        .catch(fail),
                  })
                }
              >
                重读磁盘文件
              </button>
            )}
          </div>
        </>
      ) : (
        <div className="tool-body">
          {newFile ? (
            <form
              className="line"
              onSubmit={(e) => {
                e.preventDefault()
                if (name.trim()) void load(name.trim())
              }}
            >
              <input
                autoFocus
                placeholder="如 scripts/analyze.py"
                value={name}
                onChange={(e) => path(e.target.value)}
              />
              <button className="primary" type="submit">
                打开
              </button>
            </form>
          ) : (
            <input
              placeholder="筛选课题文件"
              type="search"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          )}
          <small className="note">只向模型发送您附上的文本。新文件和历史版本保留在本机。</small>
          {(!files || pending) && <Loading />}
          {files?.length === 0 && (
            <Blank>课题目录为空，可以新建文本、导入资料或让 AI 写入文件。</Blank>
          )}
          {files
            ?.filter((x) => x.path.toLowerCase().includes(query.toLowerCase()))
            .map((f) => {
              const action = fileAction(f)
              const visual = action === 'preview'
              const locate = action === 'locate'
              return (
                <div className="file-row" key={f.path}>
                  <button
                    title={locate ? '在' + fileManager + '中显示' : f.path}
                    onClick={() =>
                      locate
                        ? void call('file.locate', { path: f.path }).catch(fail)
                        : visual
                          ? preview(f)
                          : void load(f.path)
                    }
                  >
                    {visual ? (
                      <Orbit size={17} />
                    ) : locate ? (
                      <FolderOpen size={16} />
                    ) : (
                      <FileText size={16} />
                    )}
                    <span>
                      {f.path}
                      <small>
                        {size(f.size)}
                        {locate && ' · ' + fileManager}
                      </small>
                    </span>
                  </button>
                  {!visual && !locate && f.size <= 54000 && (
                    <IconButton
                      label="加入本轮对话"
                      onClick={() => {
                        attach(f.path)
                        toast('已附上 ' + f.path)
                      }}
                    >
                      <Paperclip />
                    </IconButton>
                  )}
                </div>
              )
            })}
          {files && files.length >= 240 && (
            <small>仅列前 240 项。请在{fileManager}中查看全部文件。</small>
          )}
        </div>
      )}
    </>
  )
}
