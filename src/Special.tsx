import { basename } from './desktop'
import { useEffect, useRef, useState } from 'react'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import { ArrowUpRight, FolderOpen, Power, RotateCcw, Minus, Plus, Play, Pause } from 'lucide-react'
import { useLab, listenEngine, choose, type FileRow, rpc, getError } from './api'
import { Blank, IconButton, Loading, PanelHeader, Toggle } from './bits'
import { draw, type Dataset, type Camera } from './scene'

import { useSurface, terminalStyle } from './appearance'

function Pty() {
  const { palette, shown } = useSurface()
  const view = useRef<{ terminal: Terminal; resize: () => void } | null>(null)
  const { t, call, fail, modal } = useLab()
  const div = useRef<HTMLDivElement>(null)
  const [closed, close] = useState(false)
  const [session, restart] = useState(0)
  const [pid, process] = useState(0)
  const [error, report] = useState('')
  useEffect(() => {
    if (!div.current) return
    let running = true
    const terminal = new Terminal({
      fontFamily: '"SF Mono", Menlo, Consolas, monospace',
      fontSize: shown.editorSize,
      minimumContrastRatio: 4.5,
      lineHeight: 1.28,
      scrollback: 2500,
      cursorBlink: true,
      theme: terminalStyle(palette),
    })
    const fit = new FitAddon()
    terminal.loadAddon(fit)
    terminal.open(div.current)
    fit.fit()
    let seq = -1,
      own = 0
    const backlog: any[] = []
    const put = (data: string) =>
      terminal.write(Uint8Array.from(atob(data), (c) => c.charCodeAt(0)))
    let chain = Promise.resolve()
    const send = (v: Record<string, unknown>) => {
      chain = chain
        .then(() => (running && own ? rpc<void>('term.feed', { topic: t.id, ...v }) : undefined))
        .catch(fail)
    }
    function chunk(p: any) {
      if (p.pid === own && p.seq > seq) {
        seq = p.seq
        put(p.data)
      }
    }
    let release: (() => void) | undefined
    async function begin() {
      release = await listenEngine(({ event, payload: p }) => {
        if (!running || p.topic !== t.id) return
        if (event === 'pty') {
          if (!own) backlog.push(p)
          else chunk(p)
        }
        if (event === 'pty-exit' && own === p.pid) {
          own = 0
          close(true)
          process(0)
        }
      })
      if (!running) {
        release()
        return
      }
      const init = await rpc<{ data: string; seq: number; pid: number }>('term.open', {
        topic: t.id,
        cols: terminal.cols,
        rows: terminal.rows,
      })
      if (!running) return
      own = init.pid
      seq = init.seq
      process(own)
      put(init.data)
      backlog.forEach(chunk)
      backlog.length = 0
      terminal.onData((data) => send({ data }))
      terminal.focus()
    }
    void begin().catch((e) => report(getError(e)))
    let handle = 0
    const resize = () => {
      clearTimeout(handle)
      handle = window.setTimeout(() => {
        if (!running || closed) return
        fit.fit()
        if (own) send({ cols: terminal.cols, rows: terminal.rows })
      }, 100)
    }
    view.current = { terminal, resize }
    const ro = new ResizeObserver(resize)
    ro.observe(div.current)
    return () => {
      running = false
      clearTimeout(handle)
      release?.()
      ro.disconnect()
      view.current = null
      terminal.dispose()
    }
  }, [session, t.id])
  useEffect(() => {
    const v = view.current
    if (!v) return
    v.terminal.options.theme = terminalStyle(palette)
    const update = () => {
      const root = document.documentElement.style
      const family =
        root.getPropertyValue('--picked-code') || '"SF Mono", Menlo, Consolas, monospace'
      const size = parseInt(root.getPropertyValue('--picked-code-size')) || shown.editorSize
      if (v.terminal.options.fontSize !== size || v.terminal.options.fontFamily !== family) {
        v.terminal.options.fontSize = size
        v.terminal.options.fontFamily = family
        v.resize()
      }
    }
    update()
    window.addEventListener('typography-change', update)
    return () => window.removeEventListener('typography-change', update)
  }, [palette, shown.editorSize, session, t.id])
  return (
    <>
      <PanelHeader
        title="terminal"
        extra={
          pid ? (
            <IconButton
              label="结束终端"
              onClick={() =>
                modal({
                  type: 'confirm',
                  title: '结束此终端？',
                  body: '当前终端及其前台进程将退出。关闭侧栏可以保留终端。',
                  yes: () => void call('term.close').catch(fail),
                })
              }
            >
              <Power />
            </IconButton>
          ) : undefined
        }
      />
      <div className="term-meta" title={t.dir}>
        {t.title} · {pid ? '进程 ' + pid : closed ? '已退出' : '本地 Shell'}
      </div>
      <div className="pty" ref={div} />
      {closed || error ? (
        <div className="pad">
          {error && <p className="warning">{error}</p>}
          <button
            className="secondary"
            onClick={() => {
              close(false)
              report('')
              restart((n) => n + 1)
            }}
          >
            打开新终端
          </button>
        </div>
      ) : (
        <small className="pad">仅您操作 · 使用当前系统账户权限 · 关闭侧栏后保留</small>
      )}
    </>
  )
}
const initial = (): Camera => ({ rx: -0.32, ry: 0.55, zoom: 1 })
function Scope({ file }: { file?: FileRow }) {
  const { t, call, fail } = useLab()
  const [catalogue, set] = useState<FileRow[]>([])
  const [companion, connectApp] = useState<string | null>(null)
  const [selected, pick] = useState<FileRow | undefined>(file)
  const [data, put] = useState<Dataset>()
  const [loading, wait] = useState(false)
  const [frame, seek] = useState(0)
  const [cutoff, cut] = useState(3)
  const [bonds, connect] = useState(true)
  const [box, outline] = useState(true)
  const [level, iso] = useState(0.24)
  const [playing, play] = useState(false)
  const [error, report] = useState('')
  const canvas = useRef<HTMLCanvasElement>(null)
  const camera = useRef(initial())
  const dragging = useRef<[number, number] | null>(null)
  const paint = useRef(() => {})
  const id = (x: FileRow) => (x.sample ? 'sample:' : x.external ? 'external:' : 'room:') + x.path
  useEffect(() => {
    void call<{ files: FileRow[]; companion?: string | null }>('scope.list')
      .then((x) => {
        const rows = file && !x.files.find((y) => id(y) === id(file)) ? [file, ...x.files] : x.files
        set(rows)
        connectApp(x.companion || null)
        pick(
          file ||
            rows.find((r) => !r.sample) ||
            rows.find((r) => r.path.endsWith('.md3')) ||
            rows[0],
        )
      })
      .catch(fail)
  }, [file, t.id])
  useEffect(() => {
    let current = true
    if (!selected) return
    report('')
    wait(true)
    const timer = setTimeout(
      () => {
        void call<Dataset>('scope.load', { file: selected, frame, cutoff })
          .then((d) => {
            if (current) put(d)
          })
          .catch((e) => {
            if (current) {
              report(getError(e))
              put(undefined)
              play(false)
            }
          })
          .finally(() => {
            if (current) wait(false)
          })
      },
      playing ? 5 : 85,
    )
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [selected, frame, cutoff])
  useEffect(() => {
    if (playing && !loading && data?.frameCount && data.frameCount > 1) {
      const timer = setTimeout(() => seek((n) => (n + 1) % data.frameCount), 175)
      return () => clearTimeout(timer)
    }
  }, [data, playing, loading])
  useEffect(() => {
    const el = canvas.current
    if (!el || !data) return
    let request = 0
    paint.current = () => {
      cancelAnimationFrame(request)
      request = requestAnimationFrame(() => draw(el, data, camera.current, { bonds, box, level }))
    }
    const ro = new ResizeObserver(() => paint.current())
    ro.observe(el)
    paint.current()
    return () => {
      ro.disconnect()
      cancelAnimationFrame(request)
    }
  }, [data, bonds, box, level])
  function select(x?: FileRow) {
    play(false)
    seek(0)
    put(undefined)
    camera.current = initial()
    pick(x)
  }
  function zoom(factor: number) {
    camera.current.zoom = Math.max(0.3, Math.min(8, camera.current.zoom * factor))
    paint.current()
  }
  async function browse() {
    const p = await choose(false, false, ['md3', 'cube', 'cub', 'xyz'])
    if (typeof p !== 'string') return
    const x: FileRow = { external: p, path: basename(p), size: 0, ts: 0 }
    set((a) => [x, ...a.filter((y) => !y.external)])
    select(x)
  }
  return (
    <>
      <PanelHeader
        title="scope"
        extra={
          <>
            <IconButton label="只读打开数据" onClick={() => void browse().catch(fail)}>
              <FolderOpen />
            </IconButton>
            {selected && companion && (
              <IconButton
                label={'用 ' + companion + ' 打开'}
                onClick={() =>
                  void call('scope.load', {
                    file: selected,
                    native: true,
                  }).catch(fail)
                }
              >
                <ArrowUpRight />
              </IconButton>
            )}
          </>
        }
      />
      <div className="tool-body visual">
        {catalogue.length > 0 && (
          <select
            value={selected ? id(selected) : ''}
            aria-label="选择数据"
            onChange={(e) => select(catalogue.find((x) => id(x) === e.target.value))}
          >
            {catalogue.map((x) => (
              <option key={id(x)} value={id(x)}>
                {(x.sample ? '示例 · ' : x.external ? '外部 · ' : '') + x.path}
              </option>
            ))}
          </select>
        )}
        <div className="scene">
          {data && (
            <canvas
              ref={canvas}
              aria-label="三维原子结构"
              onPointerDown={(e) => {
                dragging.current = [e.clientX, e.clientY]
                e.currentTarget.setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => {
                if (!dragging.current) return
                camera.current.ry += (e.clientX - dragging.current[0]) * 0.011
                camera.current.rx += (e.clientY - dragging.current[1]) * 0.011
                dragging.current = [e.clientX, e.clientY]
                paint.current()
              }}
              onPointerUp={() => (dragging.current = null)}
              onPointerCancel={() => (dragging.current = null)}
              onWheel={(e) => zoom(Math.exp(-e.deltaY * 0.004))}
            />
          )}
          {loading && !data && <Loading />}
          {!loading && !selected && <Blank>打开 MD3、CUBE 或 XYZ 数据。文件仅在本机解析。</Blank>}
          {error && <Blank>{error}</Blank>}
          {data && (
            <div className="zoom">
              <IconButton label="缩小" onClick={() => zoom(0.8)}>
                <Minus />
              </IconButton>
              <IconButton label="放大" onClick={() => zoom(1.25)}>
                <Plus />
              </IconButton>
              <IconButton
                label="重置视角"
                onClick={() => {
                  camera.current = initial()
                  paint.current()
                }}
              >
                <RotateCcw />
              </IconButton>
            </div>
          )}
        </div>
        {data && (
          <>
            <div className="line">
              <b>{data.atomCount.toLocaleString()} 个原子</b>
              <div className="fill" />
              <small>拖动旋转 · 滚动缩放</small>
            </div>
            <small>{data.comment || data.title}</small>
            {data.frameCount > 1 && (
              <div className="line">
                <IconButton label={playing ? '暂停' : '播放轨迹'} onClick={() => play(!playing)}>
                  {playing ? <Pause /> : <Play />}
                </IconButton>
                <input
                  type="range"
                  min={0}
                  max={data.frameCount - 1}
                  value={frame}
                  aria-label="轨迹帧"
                  onChange={(e) => {
                    play(false)
                    seek(Number(e.target.value))
                  }}
                />
                <small>
                  {data.frameIndex + 1} / {data.frameCount}
                </small>
              </div>
            )}
            <Toggle label="显示晶胞" on={box} change={outline} />
            <Toggle label="显示近邻连线" on={bonds} change={connect} />
            {bonds && data.type !== 'xyz' && (
              <label>
                截断半径 · {cutoff.toFixed(1)} Å
                <input
                  type="range"
                  min=".5"
                  max="5"
                  step=".1"
                  value={cutoff}
                  onChange={(e) => cut(Number(e.target.value))}
                />
              </label>
            )}
            {data.volume && (
              <label>
                体数据点云阈值 · {level.toFixed(2)} × 最大绝对值
                <input
                  type="range"
                  min=".02"
                  max=".95"
                  step=".01"
                  value={level}
                  onChange={(e) => iso(Number(e.target.value))}
                />
              </label>
            )}
            {data.atomCount > 6000 && (
              <small>侧栏抽样最多 6,000 个原子，精细查看请在原生应用打开。</small>
            )}
            <small className="note">侧栏用于快速预览。近邻连线仅按距离判断，不表示化学键。</small>
          </>
        )}
      </div>
    </>
  )
}
export default function Special({ type, file }: { type: 'scope' | 'terminal'; file?: FileRow }) {
  return type === 'scope' ? <Scope file={file} /> : <Pty />
}
