import { shortcut } from './desktop'
import { useLayoutEffect, useRef, useState, lazy, Suspense, type ReactNode } from 'react'
import {
  ArrowLeft,
  BookOpen,
  Check,
  CodeXml,
  Copy,
  Download,
  FileUp,
  Palette as Brush,
  RotateCcw,
  Trash2,
  X,
} from 'lucide-react'
import { choose, getError, useLab } from './api'
import {
  current,
  original,
  presets,
  useSurface,
  type Appearance,
  type Library,
  type Palette,
} from './appearance'
import { Contours } from './Contours'
import { IconButton, Loading } from './bits'
import guide from '../docs/THEMES.md?raw'
import './studio.css'

const Markdown = lazy(() => import('./Markdown'))
const stringify = (theme: Palette) => JSON.stringify(theme, null, 2)

// Format differences and field order are not a reason to replace a theme.
function same(a: Palette, b: Palette) {
  return (
    a.id === b.id &&
    a.name === b.name &&
    a.author === b.author &&
    a.version === b.version &&
    a.mode === b.mode &&
    a.radius === b.radius &&
    a.readingFont === b.readingFont &&
    (Object.keys(a.colors) as (keyof Palette['colors'])[]).every((k) => a.colors[k] === b.colors[k])
  )
}

function Swatch({ theme }: { theme?: Palette }) {
  const c = (theme ?? presets.light).colors
  return (
    <span className="chips" aria-hidden>
      <i style={{ background: c.surface }} />
      <i style={{ background: theme ? c.tint : presets.dark.colors.surface }} />
      <i style={{ background: theme ? c.brand : presets.dark.colors.brand }} />
    </span>
  )
}

const colorLabels = {
  surface: '主背景',
  quiet: '侧栏',
  ink: '正文',
  muted: '辅助文字',
  brand: '强调色',
  onBrand: '按钮文字',
  tint: '选中底色',
}

// Keep hand-edited text, spacing and even syntax errors intact. Only the engine can accept a theme.
function Inks({
  source,
  write,
  disabled,
}: {
  source: string
  write: (s: string) => void
  disabled: boolean
}) {
  if (source.length > 32768) return null
  const fields = [
    ...source.matchAll(/"(surface|quiet|ink|muted|brand|onBrand|tint)"\s*:\s*"(#[a-fA-F0-9]{6})"/g),
  ]
  if (fields.length !== 7 || new Set(fields.map((f) => f[1])).size !== 7) return null
  return (
    <div className="ink-editor" role="group" aria-label="七色调色板">
      {Object.entries(colorLabels).map(([key, label]) => {
        const field = fields.find((f) => f[1] === key)!
        const offset = field.index! + field[0].indexOf('#')
        return (
          <label key={key} title={key + ' · ' + field[2]}>
            <input
              type="color"
              aria-label={label + ' · ' + key}
              value={field[2]}
              disabled={disabled}
              onChange={(e) =>
                write(
                  source.slice(0, offset) + e.target.value.toUpperCase() + source.slice(offset + 7),
                )
              }
            />
            {label}
          </label>
        )
      })}
    </div>
  )
}

function Sample({ t }: { t: Palette }) {
  return (
    <section className="impression" aria-label="正文与代码预览">
      <div className="specimen">
        <div>
          <small>研究手记</small>
          <h3>两条扩散路径</h3>
        </div>
        <Contours seed="Two pathways" />
      </div>
      <p>相同的起点与终点，途中经过的鞍点却可能不同。</p>
      <div className="formula">
        <span>能垒</span>
        <code>ΔE = E‡ − E₀</code>
      </div>
      <div className="ink-strip" aria-hidden>
        {Object.entries(t.colors).map(([key, color]) => (
          <i key={key} style={{ background: color }} title={key + ' ' + color} />
        ))}
      </div>
    </section>
  )
}

function Slider({
  label,
  value,
  adjust,
}: {
  label: string
  value: number
  adjust: (n: number) => void
}) {
  return (
    <label className="size-control">
      {label}
      <input
        type="range"
        min="12"
        max="20"
        step="1"
        aria-label={label}
        aria-valuetext={value + ' px'}
        value={value}
        onChange={(e) => adjust(e.target.valueAsNumber)}
      />
      <output>{value} px</output>
    </label>
  )
}

type Pending = { old: Palette; replacement?: Palette }
type View = 'sample' | 'guide' | 'json'

export default function ThemeStudio({ incoming }: { incoming?: Palette }) {
  const { call, modal, toast } = useLab()
  const { night, base, problem, reload, preview, accept } = useSurface()
  const dialog = useRef<HTMLDialogElement>(null)
  const index = useRef(0)
  const [view, pane] = useState<View>('sample')
  const [fromGuide, back] = useState<View>('sample')
  const [json, edit] = useState('')
  const [draft, setDraft] = useState<Appearance>()
  const [pending, ask] = useState<Pending>()
  const [error, warn] = useState('')
  const [message, note] = useState('')
  const [busy, setBusy] = useState('')
  const [version, remember] = useState('')

  useLayoutEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => {
      index.current++
      el.close()
      preview()
    }
  }, [preview])
  useLayoutEffect(() => {
    if (!base || base.revision === version) return
    const { current, installed, readingSize, editorSize } = base
    const initial = { current, installed, readingSize, editorSize }
    remember(base.revision)
    setDraft(initial)
    ask(undefined)
    warn('')
    note('')
    if (incoming && !version) stage(incoming, initial)
  }, [base, version, incoming])
  useLayoutEffect(() => {
    if (draft) preview(draft)
  }, [draft, preview])
  useLayoutEffect(() => {
    dialog.current?.querySelector('.proof')?.scrollTo?.(0, 0)
    if (view === 'json') dialog.current?.querySelector('textarea')?.focus()
    else if (view === 'guide') dialog.current?.querySelector<HTMLElement>('.proof')?.focus()
  }, [view])

  const t = draft && current(draft, night)
  const custom = draft?.installed.find((x) => x.id === draft.current)
  function reset() {
    ask(undefined)
    warn('')
    note('')
  }
  function select(changes: Partial<Appearance>) {
    if (!draft) return
    reset()
    setDraft({ ...draft, ...changes })
  }
  function close() {
    if (busy !== 'save') modal(null)
  }
  function switchTo(v: View) {
    reset()
    if (v === 'guide') back(view)
    pane(v)
  }

  function stage(theme: Palette, from: Appearance) {
    reset()
    const old = from.installed.find((p) => p.id === theme.id)
    const builtin = Object.entries(presets).find(([, p]) => same(theme, p))
    if (old && !same(old, theme)) {
      ask({ old, replacement: theme })
      pane('sample')
      return
    }
    const key = old?.id ?? builtin?.[0]
    if (!key && from.installed.length >= 24) {
      warn('最多保存 24 个自定义主题，请先移除一项。')
      return
    }
    setDraft({
      ...from,
      current: key ?? theme.id,
      installed: key ? from.installed : [...from.installed, theme],
    })
    pane('sample')
    note(key ? '已选中相同的主题。' : '已通过检查，应用后将保留这份主题。')
  }

  function confirm() {
    if (!draft || !pending) return
    const { old, replacement } = pending
    select({
      current: replacement?.id ?? (draft.current === old.id ? 'auto' : draft.current),
      installed: replacement
        ? draft.installed.map((p) => (p.id === old.id ? replacement : p))
        : draft.installed.filter((p) => p.id !== old.id),
    })
    note(
      replacement ? '已预览新版本，取消可恢复原版。' : '应用后将从本机主题列表移除，原文件保留。',
    )
  }

  async function work(kind: string, operation: (live: () => boolean) => Promise<void>) {
    if (busy) return
    const seq = ++index.current
    const live = () => seq === index.current
    setBusy(kind)
    warn('')
    note('')
    try {
      await operation(live)
    } catch (e) {
      if (live()) warn(getError(e))
    } finally {
      if (live()) setBusy('')
    }
  }
  function writeJson(s: string) {
    warn('')
    note('')
    edit(s)
  }
  function importTheme(text?: string) {
    if (!draft) return
    void work('read', async (live) => {
      if (text !== undefined && new TextEncoder().encode(text).length > 32768)
        throw Error('主题最多 32 KiB。')
      const path = text === undefined ? await choose(false, false, ['json']) : null
      if (!live() || (text === undefined && typeof path !== 'string')) return
      const result = await call<Palette>('theme.preview', text === undefined ? { path } : { text })
      if (live()) stage(result, draft)
    })
  }
  function share() {
    if (!t) return
    void work('export', async (live) => {
      const directory = await choose(true)
      if (!live() || typeof directory !== 'string') return
      const name = await call<string>('theme.export', { directory, manifest: t })
      if (live()) note('已导出 ' + name + '，可直接导入 Adatom。')
    })
  }
  function save() {
    if (!draft || !base || pending || view !== 'sample') return
    void work('save', async (live) => {
      const saved = await call<Library>('theme.save', { draft, revision: version })
      if (live()) {
        accept(saved)
        preview()
        modal(null)
        toast('已保存工作台外观。')
      }
    })
  }
  function option(id: string, theme?: Palette) {
    const selected = draft?.current === id
    return (
      <button
        key={id}
        className="stock"
        disabled={!!busy || !!pending}
        aria-pressed={selected}
        onClick={() => select({ current: id })}
        title={theme ? theme.name + ' · ' + theme.id : '日间群青，夜间夜航'}
      >
        <Swatch theme={theme} />
        <span>{theme?.name ?? '跟随系统'}</span>
        {selected && <Check size={15} />}
      </button>
    )
  }

  function notice(): ReactNode {
    if (error || problem)
      return (
        <div className="studio-note problem" role="alert">
          {error || problem}
          {(problem || error.includes('重新载入')) && (
            <button disabled={!!busy} className="text-link" onClick={reload}>
              重新载入
            </button>
          )}
        </div>
      )
    if (pending)
      return (
        <div className="compare" role="alert">
          <div>
            {pending.replacement ? (
              <>
                <strong>更换同编号主题？</strong> {pending.old.name} v{pending.old.version} →{' '}
                {pending.replacement.name} v{pending.replacement.version}
              </>
            ) : (
              <>从主题列表移除「{pending.old.name}」？</>
            )}
            <small>{pending.old.id}</small>
          </div>
          <button onClick={() => ask(undefined)}>保留原版</button>
          <button className="primary" onClick={confirm}>
            {pending.replacement ? '替换并预览' : '确认移除'}
          </button>
        </div>
      )
    if (message)
      return (
        <div className="studio-note" role="status">
          {message}
        </div>
      )
    if (base?.invalid)
      return (
        <div className="studio-note" role="alert">
          跳过 {base.invalid} 项损坏的设置。应用后仅保留有效项。
        </div>
      )
    return null
  }
  return (
    <dialog
      className="studio"
      ref={dialog}
      aria-labelledby="theme-heading"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <header>
        {view === 'sample' ? (
          <Brush size={18} />
        ) : (
          <IconButton
            label="返回"
            onClick={() => switchTo(view === 'guide' ? fromGuide : 'sample')}
            disabled={!!busy}
          >
            <ArrowLeft />
          </IconButton>
        )}
        <h2 id="theme-heading">
          {view === 'sample' ? '外观与主题' : view === 'guide' ? '主题制作指南' : '主题 JSON'}
        </h2>
        <div className="fill" />
        {view !== 'guide' && (
          <button
            className="studio-tool"
            disabled={!!busy || !!pending}
            onClick={() => switchTo('guide')}
          >
            <BookOpen size={15} />
            制作指南
          </button>
        )}
        <IconButton label="关闭主题设置" disabled={busy === 'save'} onClick={close}>
          <X />
        </IconButton>
      </header>
      {view === 'guide' ? (
        <div className="proof manual" tabIndex={0}>
          <Suspense fallback={<Loading />}>
            <Markdown value={guide} />
          </Suspense>
        </div>
      ) : view === 'json' ? (
        <div className="proof json-pane">
          <p>
            点色块调色，或用 {shortcut('A')}、{shortcut('V')} 粘贴 Adatom 的主题。另存新主题时请更换
            id 和名称。
          </p>
          <Inks source={json} write={writeJson} disabled={!!busy} />
          <textarea
            aria-label="主题 JSON"
            spellCheck={false}
            autoCapitalize="off"
            value={json}
            readOnly={!!busy}
            onChange={(e) => writeJson(e.target.value)}
          />
          <span>adatom.theme.v1 · 最多 32 KiB</span>
        </div>
      ) : draft && t ? (
        <div className="studio-body">
          <div className="stocks">
            <nav className="stock-list" aria-label="主题列表">
              {option('auto')}
              <h3>内置</h3>
              {Object.entries(presets).map(([k, v]) => option(k, v))}
              <h3>
                自定义 <span>{draft.installed.length} / 24</span>
              </h3>
              {draft.installed.map((p) => option(p.id, p))}
              {!draft.installed.length && <p>可导入 Adatom 主题</p>}
            </nav>
            <button
              className="studio-tool stock-import"
              disabled={!!busy || !!pending}
              onClick={() => importTheme()}
            >
              <FileUp size={15} />
              导入主题
            </button>
          </div>
          <div className="proof">
            <div className="plate-heading">
              <div className="plate-label">
                <h3 title={t.name}>{t.name}</h3>
                <span title={t.id}>
                  {[t.author, 'v' + t.version, t.mode === 'dark' ? '深色' : '浅色']
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </div>
              <div className="fill" />
              <button
                className="studio-tool"
                disabled={!!busy || !!pending}
                onClick={() => {
                  edit(stringify(t))
                  switchTo('json')
                }}
              >
                <CodeXml size={16} />
                编辑 JSON
              </button>
              <button
                className="studio-tool"
                title="导出当前主题供 Adatom 或另一台电脑导入"
                disabled={!!busy || !!pending}
                onClick={share}
              >
                <Download size={15} />
                导出
              </button>
              {custom && (
                <IconButton
                  label="移除自定义主题"
                  disabled={!!busy || !!pending}
                  onClick={() => {
                    reset()
                    ask({ old: custom })
                  }}
                >
                  <Trash2 />
                </IconButton>
              )}
            </div>
            <Sample t={t} />
            <div className="scale-pair">
              <Slider
                label="正文字号"
                value={draft.readingSize}
                adjust={(readingSize) => {
                  if (!busy && !pending) select({ readingSize })
                }}
              />
              <Slider
                label="代码字号"
                value={draft.editorSize}
                adjust={(editorSize) => {
                  if (!busy && !pending) select({ editorSize })
                }}
              />
            </div>
          </div>
        </div>
      ) : (
        <div className="proof">{!problem && <Loading />}</div>
      )}
      {notice()}
      <footer>
        {view === 'guide' ? (
          <>
            <div className="fill" />
            <button className="primary" onClick={() => switchTo(fromGuide)}>
              返回{fromGuide === 'json' ? '编辑' : '预览'}
            </button>
          </>
        ) : view === 'json' ? (
          <>
            <button
              className="studio-tool"
              disabled={!!busy}
              onClick={() =>
                void work('copy', async (live) => {
                  try {
                    await navigator.clipboard.writeText(json)
                    if (live()) note('已复制 JSON。')
                  } catch {
                    throw Error(
                      '请在编辑区使用 ' + shortcut('A') + '、' + shortcut('C') + ' 复制主题。',
                    )
                  }
                })
              }
            >
              <Copy size={15} />
              复制 JSON
            </button>
            <div className="fill" />
            <button disabled={!!busy} onClick={() => switchTo('sample')}>
              返回预览
            </button>
            <button disabled={!!busy} className="primary" onClick={() => importTheme(json)}>
              检查并预览
            </button>
          </>
        ) : (
          <>
            <button
              className="studio-tool"
              title="恢复跟随系统和默认字号，保留自定义主题"
              disabled={!draft || !!busy || !!pending}
              onClick={() => select(original)}
            >
              <RotateCcw size={14} />
              恢复默认
            </button>
            <div className="fill" />
            <button disabled={busy === 'save'} onClick={close}>
              取消
            </button>
            <button
              className="primary"
              onClick={save}
              disabled={!draft || !!busy || !!pending || !!problem}
            >
              {busy === 'save' ? '保存中…' : '应用主题'}
            </button>
          </>
        )}
      </footer>
    </dialog>
  )
}
