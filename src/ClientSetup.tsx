import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Check,
  CircleCheck,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  X,
} from 'lucide-react'
import { getError, size, useLab } from './api'
import { Badge, IconButton, Mark } from './bits'
import './clientSetup.css'

const clients = {
  gpt: ['ChatGPT', 'Codex CLI', 'https://developers.openai.com/codex/cli/'],
  claude: ['Claude', 'Claude Code', 'https://code.claude.com/docs/en/setup'],
  gemini: ['Gemini', 'Antigravity CLI', 'https://antigravity.google/docs/install/?tab=cli'],
}
type Key = keyof typeof clients
const keys = Object.keys(clients) as Key[]
type Job = {
  stage:
    | 'queued'
    | 'download'
    | 'verify'
    | 'install'
    | 'ready'
    | 'cancelled'
    | 'error'
    | 'login'
    | 'checking'
    | 'signedIn'
    | 'signIn'
  received?: number
  error?: string
}
type Status = {
  mode: 'ask' | 'offline' | 'on'
  platform: string
  found: Record<Key | 'deepseek', boolean>
  busy: boolean
  stopping: boolean
  packages: Partial<Record<Key, { size: number; version: string }>>
  jobs: Partial<Record<Key, Job>>
}

const activity = {
  queued: '等待中',
  download: '下载中',
  verify: '校验文件',
  install: '安装中',
  checking: '检查登录中',
  login: '请在浏览器中登录',
}

function label(job: Job | undefined, found: boolean) {
  if (job?.stage === 'signedIn') return '已登录'
  if (job?.stage === 'signIn') return '未确认登录'
  if (job?.stage === 'cancelled') return '已取消'
  if (job?.stage === 'error') return '操作未完成'
  if (job && job.stage in activity) return activity[job.stage as keyof typeof activity]
  return found ? '已安装' : '未安装'
}

function instruction(status?: Status) {
  if (!status) return '每个工具都可以单独使用。'
  const jobs = Object.values(status.jobs)
  if (status.busy) {
    if (status.stopping) return '正在取消。已经安装的工具会保留。'
    if (jobs.some((j) => j.stage === 'login')) return '请在官方页面完成登录，再回到这里。'
    if (jobs.some((j) => j.stage === 'checking')) return '正在向客户端确认登录状态。'
    return '安装期间可以继续记笔记。稍后从「连接 AI」查看结果。'
  }
  if (jobs.some((j) => j.stage === 'signIn')) return '点「去登录」，在打开的官方页面完成授权。'
  if (jobs.some((j) => j.stage === 'signedIn'))
    return '已登录的工具可以开始对话。发送前请核对输入框左下角的成员名。'
  if (keys.every((k) => status.found[k])) return '工具都已安装。选你想用的一家，点「检查登录」。'
  if (!status.platform) return '如果工具已经安装，可以直接检查登录。'
  if (keys.some((k) => status.found[k]))
    return '已有工具可直接点「检查登录」。需要其他工具时再勾选下载。'
  return '还没有找到 AI 工具。按已有账号勾选，装一个就够了。'
}

function hint(status: Status, selected: Key[]) {
  if (status.busy) {
    if (Object.values(status.jobs).some((j) => j.stage === 'login')) {
      return '若浏览器没有打开，可取消后查看右侧的官方指南。'
    }
    if (Object.values(status.jobs).some((j) => j.stage === 'download')) {
      return '下载完成后会自动校验。单项失败不影响其他工具。'
    }
    return '向导不会试发消息，也不会设置你的课题成员。'
  }
  if (selected.length) return '从官方站点下载并校验。只为当前用户安装，不修改系统环境变量。'
  return '检查登录可能联网，账号可能需要订阅。向导不会试发消息。'
}

export default function ClientSetup({ onUse }: { onUse: (id: string) => void }) {
  const { b, t, modal, call, sync, toast } = useLab()
  const dialog = useRef<HTMLDialogElement>(null)
  const detect = useRef<HTMLButtonElement>(null)
  const [selected, select] = useState<Key[]>([])
  const [status, update] = useState<Status>()
  const [pending, wait] = useState(false)
  const [error, warn] = useState('')
  const welcome = (status?.mode ?? b.clientMode) !== 'on'
  const busy = !!status?.busy
  const disabled = pending || busy
  const amount = selected.reduce((sum, k) => sum + (status?.packages[k]?.size ?? 0), 0)
  const first = b.clientMode === 'ask'

  useEffect(() => {
    const d = dialog.current!
    d.showModal()
    detect.current?.focus()
    if (!welcome) void perform('setup.status')
    return () => d.close()
  }, [])

  // Only poll while a download or a sign-in is running. One request at a time.
  useEffect(() => {
    if (!status?.busy || pending || error) return
    let alive = true
    const timer = window.setTimeout(async () => {
      try {
        const next = await call<Status>('setup.status')
        if (!alive) return
        if (!next.busy) await sync()
        if (alive) update(next)
      } catch (e) {
        if (alive) warn(getError(e))
      }
    }, 450)
    return () => {
      alive = false
      window.clearTimeout(timer)
    }
  }, [status, pending, error])

  async function perform(method: string, data?: Record<string, unknown>) {
    if (pending) return
    wait(true)
    warn('')
    try {
      if (method === 'refresh') {
        await call('refresh')
        await sync()
      }
      const next = await call<Status>(method === 'refresh' ? 'setup.status' : method, data)
      if (method === 'setup.status' && !next.busy && status?.busy) await sync()
      update(next)
      if (method === 'refresh' || method === 'setup.install') select([])
      if (method === 'setup.skip') {
        await sync()
        modal(null)
      }
    } catch (e) {
      warn(getError(e))
    } finally {
      wait(false)
    }
  }

  function leave() {
    if (pending) return
    if (first && welcome) {
      void perform('setup.skip')
      return
    }
    if (busy) toast('操作会继续。可在「成员与模型 → 连接 AI」查看进度。')
    modal(null)
  }

  function toggle(key: Key) {
    select((prev) => (prev.includes(key) ? prev.filter((item) => item !== key) : [...prev, key]))
  }

  function row(key: Key) {
    const [name, title, url] = clients[key]
    const job = status!.jobs[key]
    const found = status!.found[key]
    const pkg = status!.packages[key]
    const active = job && job.stage in activity
    const done = job?.stage === 'signedIn'
    const canLogin = job?.stage === 'signIn' || job?.stage === 'error'
    const member = t.members.find((m) => m.provider === key && m.enabled)
    const checked = selected.includes(key)
    const selectable = !found && !!pkg && !active
    const downloading = job?.stage === 'download' && pkg
    return (
      <li key={key} className={checked ? 'chosen' : ''}>
        <div className="client-line">
          <label>
            {selectable && (
              <input
                type="checkbox"
                checked={checked}
                disabled={disabled}
                aria-label={'选择安装 ' + title}
                onChange={() => toggle(key)}
              />
            )}
            <Badge name={name} provider={key} />
            <span>
              <b>{name}</b>
              <small>
                {title}
                {!found && pkg && ' · ' + pkg.version}
              </small>
            </span>
          </label>
          <div className="fill" />
          <span className={'client-state' + (done ? ' ok' : '')}>
            {active ? (
              <LoaderCircle size={14} className="spin" />
            ) : (
              done && <CircleCheck size={15} />
            )}
            {label(job, found)}
            {downloading && ' ' + Math.floor((100 * (job.received ?? 0)) / pkg.size) + '%'}
          </span>
          {found &&
            !active &&
            (done ? (
              member ? (
                <button
                  className="client-action"
                  disabled={disabled}
                  aria-label={'使用 ' + member.name + ' 对话'}
                  onClick={() => {
                    onUse(member.id)
                    modal(null)
                  }}
                >
                  开始对话 <ArrowRight size={14} />
                </button>
              ) : (
                <small>成员未启用</small>
              )
            ) : (
              <button
                className="client-action"
                disabled={disabled}
                aria-label={name + (canLogin ? ' 去登录' : ' 检查登录')}
                onClick={() =>
                  void perform(canLogin ? 'setup.login' : 'setup.check', {
                    provider: key,
                  })
                }
              >
                {canLogin ? '去登录' : '检查登录'}
              </button>
            ))}
          {selectable && <small className="client-size">{size(pkg.size)}</small>}
          <IconButton
            label={title + ' 官方指南'}
            onClick={() => {
              void call('web.open', { url }).catch((e) => warn(getError(e)))
            }}
          >
            <ExternalLink size={14} />
          </IconButton>
        </div>
        {downloading && (
          <progress aria-label={title + ' 下载进度'} value={job.received ?? 0} max={pkg.size} />
        )}
        {job?.error && (
          <p className="client-error" role="alert">
            {job.error}
          </p>
        )}
      </li>
    )
  }

  return (
    <dialog
      ref={dialog}
      className={'client-dialog' + (welcome ? ' intro' : '')}
      aria-labelledby="client-title"
      aria-describedby="client-explain"
      onCancel={(e) => {
        e.preventDefault()
        leave()
      }}
    >
      <div className="client-wrap">
        <header>
          <Mark width={32} />
          <h2 id="client-title">{first && welcome ? '欢迎使用 AILab' : '连接 AI'}</h2>
          <div className="fill" />
          {!welcome && (
            <small>
              {status?.platform === 'mac-arm64'
                ? 'Mac · Apple 芯片'
                : status?.platform === 'windows-x64'
                  ? 'Windows · x64'
                  : ''}
            </small>
          )}
          <IconButton
            label={busy ? '关闭向导并在后台继续' : '关闭向导'}
            disabled={pending}
            onClick={leave}
          >
            <X />
          </IconButton>
        </header>
        <div className="client-body">
          {welcome ? (
            <>
              <h3>要检测这台电脑上的 AI 工具吗？</h3>
              <p id="client-explain">选择你有账号的那一家就够了。检测后再决定是否下载。</p>
              <div className="client-choices">
                {keys.map((key) => (
                  <span key={key}>
                    <Badge provider={key} name={clients[key][0]} />
                    <b>{clients[key][0]}</b>
                    <small>{clients[key][1]}</small>
                  </span>
                ))}
              </div>
              <p className="client-help">
                <ShieldCheck size={17} />
                检测不联网，不调用模型。可随时从「工作台设置 → 连接 AI」重开。
              </p>
              {import.meta.env.VITE_AILAB_PREVIEW === '1' && (
                <p className="client-help">
                  本机预览版使用独立的课题库。安装和登录仍使用当前电脑账号。
                </p>
              )}
            </>
          ) : (
            <>
              <p id="client-explain">{instruction(status)}</p>
              {status ? (
                <>
                  <ul className="client-list">{keys.map(row)}</ul>
                  {!status.platform && (
                    <p>这台电脑暂不支持内置下载。请打开右侧官方指南，安装后重新检测。</p>
                  )}
                  <details className="client-api">
                    <summary>
                      DeepSeek · 单独计费的 API
                      {status.found.deepseek ? ' · 已检测到配置' : ''}
                    </summary>
                    无需下载客户端。请在系统中设置
                    DEEPSEEK_API_KEY，完全退出后重开，再到「成员与模型」启用。不要把密钥发到对话里。
                  </details>
                  <div role="status" className="client-help">
                    <ShieldCheck size={16} />
                    {hint(status, selected)}
                  </div>
                </>
              ) : (
                !error && <p role="status">正在读取本机状态…</p>
              )}
            </>
          )}
          {error && (
            <p className="client-error" role="alert">
              {error}
              {busy && (
                <button
                  className="text-link"
                  disabled={pending}
                  onClick={() => void perform('setup.status')}
                >
                  重新读取进度
                </button>
              )}
            </p>
          )}
        </div>
        <footer>
          {welcome ? (
            <>
              <button className="secondary" disabled={pending} onClick={leave}>
                {first ? '先记笔记' : '稍后'}
              </button>
              <button
                ref={detect}
                className="primary"
                disabled={pending}
                onClick={() => void perform('refresh')}
              >
                {pending ? '处理中…' : '检测本机'} <ArrowRight size={15} />
              </button>
            </>
          ) : busy ? (
            <>
              <button
                className="secondary"
                disabled={pending || status.stopping}
                onClick={() => void perform('setup.cancel')}
              >
                取消操作
              </button>
              <button className="primary" disabled={pending} onClick={leave}>
                在后台继续
              </button>
            </>
          ) : (
            <>
              <button
                className="client-refresh"
                disabled={pending}
                onClick={() => void perform('refresh')}
              >
                <RefreshCw size={14} /> 重新检测
              </button>
              <div className="fill" />
              {selected.length > 0 ? (
                <button
                  className="primary"
                  disabled={pending}
                  onClick={() => void perform('setup.install', { providers: selected })}
                >
                  下载并安装 {selected.length} 项 · {size(amount)}
                </button>
              ) : (
                <button className="primary" disabled={pending} onClick={leave}>
                  {status && !Object.values(status.found).some(Boolean) ? '返回工作台' : '完成'}{' '}
                  <Check size={15} />
                </button>
              )}
            </>
          )}
        </footer>
      </div>
    </dialog>
  )
}
