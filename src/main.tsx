import { desk, saveDesk } from './resume'
import { UpdateNotice } from './Updates'
import { restoreFonts } from './typography'
import { shortcut, windows } from './desktop'
import React, { useCallback, useEffect, useMemo, useRef, useState, lazy, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { listen } from '@tauri-apps/api/event'
import { invoke } from '@tauri-apps/api/core'
import { ChartNoAxesGantt, CheckCheck, Files, PanelLeft, Pencil, UsersRound } from 'lucide-react'
import {
  Lab,
  rpc,
  type Context,
  type Modal,
  type Boot,
  type Topic,
  type Panel,
  type FileRow,
  listenEngine,
  getError,
  quit,
} from './api'
import { Badge, IconButton, Loading, Mark } from './bits'
import Sidebar from './Sidebar'
import Chat from './Chat'
import Dialog from './Dialog'
import './style.css'
import './flow.css'
import './paper.css'
import './reading.css'
import { AppearanceHost } from './appearance'

const ThemeStudio = lazy(() => import('./ThemeStudio'))
const MemoryDialog = lazy(() => import('./Memory'))
const ImportDialog = lazy(() => import('./ImportDialog'))
const ClientSetup = lazy(() => import('./ClientSetup'))
const Drawer = lazy(() => import('./Drawer'))
const Special = lazy(() => import('./Special'))
if (windows) document.documentElement.dataset.platform = 'windows'

function App() {
  const [b, boot] = useState<Boot>()
  const [t, topic] = useState<Topic>()
  const [panel, show] = useState<Panel | null>(null)
  const [sidebar, side] = useState(true)
  const [dialog, modal] = useState<Modal | null>(null)
  const [error, setError] = useState('')
  const [notice, say] = useState('')
  const [preset, setPreset] = useState<{
    member?: string
    s?: string
    note?: boolean
    file?: string
    tick: number
  }>()
  const [jump, setJump] = useState<{ id: number; at: number; topic: string }>()
  const [visual, setVisual] = useState<FileRow>()
  const [version, bump] = useState(0)
  const [width, setWidth] = useState(396)
  const [changed, setChanged] = useState(false)
  const active = useRef('')
  const restoredDesk = useRef(false)
  React.useLayoutEffect(() => {
    if (b && t && t.id === active.current) saveDesk(b, { topic: t.id, panel, sidebar, width })
  }, [b?.dataDir, t?.id, panel, sidebar, width])
  const timer = useRef<number>(0)
  const revision = useRef(0)
  const welcomed = useRef(false)
  const changes = useRef(false)
  const flash = useCallback((s: string) => {
    say(s)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => say(''), 5200)
  }, [])
  const fail = useCallback((e: unknown) => flash(getError(e)), [flash])
  const [unsafeDraft, protect] = useState(false)
  useEffect(() => {
    const warning = () => protect(true)
    window.addEventListener('draft-storage-failed', warning)
    return () => window.removeEventListener('draft-storage-failed', warning)
  }, [])
  useEffect(() => {
    if (!('__TAURI_INTERNALS__' in window)) return
    void invoke('protect_edits', { active: changed || unsafeDraft || !!dialog }).catch(fail)
  }, [changed, unsafeDraft, dialog, fail])
  const asking = useRef(false)
  const onQuit = React.useEffectEvent(async () => {
    window.dispatchEvent(new Event('ailab-before-quit'))
    if (asking.current || dialog?.type === 'quit') return
    if (dialog) {
      asking.current = true
      try {
        if (await invoke<boolean>('quit_with_form')) await quit()
      } catch (e) {
        fail(e)
      } finally {
        asking.current = false
      }
      return
    }
    modal({ type: 'quit', yes: () => void quit() })
  })
  const setupFinished = React.useEffectEvent(() => {
    if (dialog?.type !== 'setup') flash('客户端操作已结束。可在「连接 AI」检查结果和登录状态。')
  })
  const sync = useCallback(async () => {
    const gen = ++revision.current
    const state = await rpc<Boot>('bootstrap')
    if (gen !== revision.current) return
    const remembered = restoredDesk.current ? undefined : desk(state)
    const preferred = active.current || remembered?.topic || state.settings.selected
    const id = state.topics.find((x) => x.id === preferred)?.id || state.topics[0].id
    active.current = id
    const detail = await rpc<Topic>('topic', { topic: id, compact: true })
    if (gen !== revision.current) return
    if (!restoredDesk.current) {
      restoredDesk.current = true
      if (remembered && id === remembered.topic) {
        side(remembered.sidebar)
        show(remembered.panel)
        setWidth(remembered.width)
      }
    }
    boot(state)
    topic(detail)
    if (!welcomed.current && state.clientMode === 'ask') {
      welcomed.current = true
      modal((current) => current ?? { type: 'setup' })
    }
    bump((n) => n + 1)
  }, [])
  const guard = useCallback((fn: () => void) => {
    if (changes.current) {
      modal({
        type: 'confirm',
        title: '暂时离开文件编辑？',
        body: '尚未保存的编辑将保留在本机草稿中，重新打开文件可继续编辑。',
        yes: () => {
          changes.current = false
          setChanged(false)
          fn()
        },
      })
    } else fn()
  }, [])
  const go = useCallback(
    (id: string, mid?: number) =>
      guard(() => {
        if (active.current !== id) {
          active.current = id
          setVisual(undefined)
          setPreset(undefined)
          void rpc('settings', { key: 'selected', value: id }).catch(fail)
          void sync().catch(fail)
        }
        setJump(mid ? { id: mid, topic: id, at: Date.now() } : undefined)
      }),
    [sync, guard, fail],
  )
  const open = useCallback(
    (name: Panel | null) =>
      guard(() => {
        show(name)
        if (name !== 'scope') setVisual(undefined)
      }),
    [guard],
  )
  const toggleSide = useCallback(() => {
    if (panel && window.innerWidth <= 970) {
      guard(() => {
        show(null)
        setVisual(undefined)
        side(true)
      })
    } else side((s) => !s)
  }, [panel, guard])
  useEffect(() => {
    let queued = 0
    const refresh = () => {
      window.clearTimeout(queued)
      queued = window.setTimeout(() => void sync().catch(fail), 75)
    }
    const hooks = [
      listenEngine(({ event, payload }) => {
        if (event === 'sync') refresh()
        if (event === 'setup-activity' && payload.busy === false) setupFinished()
      }),
      listen<string>('engine-down', (e) => setError(e.payload)),
      listen('new-topic', () => modal((current) => current ?? { type: 'new' })),
      listen('import-topic', () => modal((current) => current ?? { type: 'import' })),
      listen('quit-request', () => void onQuit()),
    ]
    void sync().catch((e) => setError(getError(e)))
    const focus = () => {
      if (document.visibilityState === 'visible') refresh()
    }
    document.addEventListener('visibilitychange', focus)
    return () => {
      document.removeEventListener('visibilitychange', focus)
      window.clearTimeout(queued)
      hooks.forEach((h) => void h.then((f) => f()))
    }
  }, [sync, fail])
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (e.isComposing || dialog || e.defaultPrevented) return
      if (e.key === 'Escape' && panel) open(null)
      if (!(e.metaKey || e.ctrlKey)) return
      const k = e.key.toLowerCase()
      if (k === 'k' || k === 'f') {
        e.preventDefault()
        open('search')
      }
      if (windows && k === 'o') {
        e.preventDefault()
        modal({ type: 'import' })
      }
      if (k === 'n') {
        e.preventDefault()
        modal({ type: 'new' })
      }
      if (k === 'b') {
        e.preventDefault()
        toggleSide()
      }
      if (k === 'j') {
        e.preventDefault()
        open(panel === 'terminal' ? null : 'terminal')
      }
      if (k === 'i') {
        e.preventDefault()
        open(panel === 'progress' ? null : 'progress')
      }
    }
    document.addEventListener('keydown', keys)
    return () => document.removeEventListener('keydown', keys)
  }, [dialog, open, panel, toggleSide])
  const ctx = useMemo<Context | undefined>(() => {
    if (!b || !t) return
    const call = <T,>(method: string, params: Record<string, unknown> = {}) =>
      rpc<T>(method, { topic: t.id, ...params })
    const change = async <T,>(method: string, p?: Record<string, unknown>) => {
      const r = await call<T>(method, p)
      await sync()
      return r
    }
    return {
      b,
      t,
      tid: t.id,
      job: b.busy.find((j) => j.topic === t.id),
      panel,
      open,
      go,
      modal,
      sync,
      toast: flash,
      fail,
      call,
      change,
      draft: (s, note) => setPreset({ s, note, tick: Date.now() }),
      attach: (file) => setPreset({ file, tick: Date.now() }),
      preview: (f) =>
        guard(() => {
          setVisual(f)
          show('scope')
        }),
    }
  }, [b, t, open, go, flash, panel, sync, fail, guard])
  if (error || !b || !t || !ctx)
    return (
      <main className="startup" data-tauri-drag-region>
        <Mark width={65} />
        <b>AILab</b>
        {error ? (
          <>
            <p>{error}</p>
            <button onClick={() => location.reload()}>重新连接</button>
            {windows && <button onClick={() => void quit()}>退出本窗口</button>}
          </>
        ) : (
          <Loading />
        )}
      </main>
    )
  const pending = t.approvals.filter((x) => x.status === 'pending').length
  const labels = b.topics.filter((n) => n.id === t.parent)
  const toggle = (p: Panel) => open(panel === p ? null : p)
  const dirty = (v: boolean) => {
    changes.current = v
    setChanged(v)
  }
  return (
    <Lab.Provider value={ctx}>
      <UpdateNotice />
      <div className={'shell ' + (sidebar ? '' : 'narrow ') + (panel ? 'has-tool' : '')}>
        {sidebar && <Sidebar />}
        <main className="conversation">
          <header className="top" data-tauri-drag-region>
            <IconButton label={'课题列表 ' + shortcut('B')} active={!sidebar} onClick={toggleSide}>
              <PanelLeft />
            </IconButton>
            {labels[0] && (
              <button className="crumb" onClick={() => go(labels[0].id)}>
                {labels[0].title} /
              </button>
            )}
            <button
              className="project-title"
              onClick={() => modal({ type: 'edit' })}
              title="编辑标题和课题说明"
            >
              <b>{t.title}</b>
              <Pencil size={13} />
            </button>
            <div className="fill" data-tauri-drag-region />
            {pending > 0 && (
              <button className="review-link" onClick={() => toggle('review')}>
                <CheckCheck size={15} />
                {pending} 待审
              </button>
            )}
            <button
              className={'faces ' + (panel === 'members' ? 'active' : '')}
              aria-label="成员与模型"
              title="成员与模型"
              onClick={() => toggle('members')}
            >
              {t.members
                .filter((m) => m.enabled)
                .slice(0, 4)
                .map((m) => (
                  <Badge key={m.id} name={m.name} provider={m.provider} small />
                ))}
              {t.members.every((m) => !m.enabled) && <UsersRound size={16} />}
            </button>
            <span className="rule" />
            <button
              className={
                'progress-link ' +
                (['progress', 'knowledge', 'tasks'].includes(panel || '') ? 'active' : '')
              }
              title={'课题进展 ' + shortcut('I')}
              aria-label={'课题进展 ' + shortcut('I')}
              onClick={() => toggle('progress')}
            >
              <ChartNoAxesGantt size={16} />
              <span>进展</span>
            </button>
            <IconButton label="课题文件" active={panel === 'files'} onClick={() => toggle('files')}>
              <Files />
              {changed && <em />}
            </IconButton>
          </header>
          <Chat
            key={t.id}
            version={version}
            preset={preset}
            jump={jump?.topic === t.id ? jump : undefined}
          />
        </main>
        {panel && (
          <aside className="drawer" style={{ width }}>
            <div
              className="resize"
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => {
                if (e.currentTarget.hasPointerCapture(e.pointerId))
                  setWidth(Math.min(850, Math.max(320, window.innerWidth - e.clientX)))
              }}
            />
            <Suspense fallback={<Loading />}>
              {panel === 'scope' || panel === 'terminal' ? (
                <Special key={t.id + panel} type={panel} file={visual} />
              ) : (
                <Drawer key={t.id + panel} type={panel} dirty={dirty} version={version} />
              )}
            </Suspense>
          </aside>
        )}
        {dialog?.type === 'setup' ? (
          <Suspense fallback={null}>
            <ClientSetup onUse={(member) => setPreset({ member, tick: Date.now() })} />
          </Suspense>
        ) : dialog?.type === 'theme' ? (
          <Suspense fallback={null}>
            <ThemeStudio incoming={dialog.incoming} />
          </Suspense>
        ) : dialog?.type === 'memory' ? (
          <Suspense fallback={null}>
            <MemoryDialog key={t.id + (dialog.target || '')} member={dialog.target} />
          </Suspense>
        ) : dialog?.type === 'import' ? (
          <Suspense fallback={null}>
            <ImportDialog />
          </Suspense>
        ) : (
          dialog && <Dialog value={dialog} key={dialog.type + (dialog.key || '')} />
        )}
        {notice && (
          <div className="toast" role="status" onClick={() => say('')}>
            {notice}
          </div>
        )}
      </div>
    </Lab.Provider>
  )
}
class Guard extends React.Component<{ children: React.ReactNode }, { error: boolean }> {
  state = { error: false }
  static getDerivedStateFromError() {
    return { error: true }
  }
  render() {
    return this.state.error ? (
      <div className="startup">
        <Mark width={56} />
        <p>界面暂时无法显示。已保存的课题仍在。</p>
        <button onClick={() => location.reload()}>重载窗口</button>
      </div>
    ) : (
      this.props.children
    )
  }
}
restoreFonts()
createRoot(document.getElementById('root')!).render(
  <Guard>
    <AppearanceHost>
      <App />
    </AppearanceHost>
  </Guard>,
)
