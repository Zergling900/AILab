import { invoke } from '@tauri-apps/api/core'
import { listen } from '@tauri-apps/api/event'
import { open } from '@tauri-apps/plugin-dialog'
import { createContext, useContext } from 'react'

export type Provider = 'gpt' | 'claude' | 'gemini' | 'deepseek'
export interface Profile {
  name: string
  model: string
  models: string[]
  effort: string
  available: boolean
  api: boolean
}
export interface Member {
  id: string
  name: string
  topic: string
  provider: Provider
  model: string
  effort: string
  enabled: number
}
export interface NodeInfo {
  id: string
  title: string
  parent: string | null
  relation: 'root' | 'merge' | 'branch'
  count: number
  pending: number
  imported: boolean
  inherited: number
}
export interface Task {
  id: number
  topic: string
  title: string
  summary: string
  state: string
  source: number | null
}
export interface Card {
  id: number
  topic: string
  body: string
  category: string
  sources: number[]
  previous: number | null
  active: number
}
export interface Stats {
  input?: number
  output?: number
  cached?: number
}
export interface Usage extends Stats {
  provider: Provider
  calls: number
  succeeded: number
  unmetered: number
  resumed: number
  chars: number
}
export interface Message {
  id: number
  topic: string
  topic_title: string
  author: string
  kind: string
  body: string
  ts: number
  clipped: boolean
  pinned: boolean
  origin?: number
  meta: {
    batch?: string
    part?: 'advice' | 'lead' | 'discussion'
    lead?: string | null
    rounds?: number
    round?: number
    opinions?: number[]
    // Older and interrupted replies may have only part of the delivery trace.
    trace?: {
      messages?: number[]
      cards?: number[]
      tasks?: number[]
      receipts?: number[]
      clipped?: number[]
      missing?: string[]
      request?: number
      memory?: {
        version: number
        through: number
        previous: number
        baseline: boolean
        changes?: number[]
        clipped?: string[]
        profile: boolean
        memo: boolean
      }
    }
    provider?: Provider
    model?: string
    effort?: string
    member?: string
    resumed?: boolean
    to?: string[]
    stats?: Stats
    warnings?: string[]
    files?: string[]
    refs?: number[]
    task?: string
    chars?: number
    legacy?: boolean
    kind?: string
    op?: string | null
    imported?: {
      name: string
      format: string
      location: string
      index: number
      url: string
      title?: string
      originalTime: boolean
    }
  }
}
export interface Approval {
  id: string
  mid: number
  status: string
  ts: number
  result: string
}
export interface FullAction extends Approval {
  before?: string
  conflict?: boolean
  action: {
    op: string
    member?: string
    title?: string
    text?: string
    path?: string
    task?: number
    state?: string
    id?: number
    category?: string
    sources?: number[]
    summary?: string
  }
}
export interface FileRow {
  path: string
  size: number
  ts: number
  sample?: boolean
  external?: string
}
export interface Topic extends NodeInfo {
  focus: string
  members: Member[]
  usage: Usage[]
  pins: { id: number; author: string; body: string }[]
  approvals: Approval[]
  dir: string
}
export interface Job {
  lead?: string | null
  phase?: 'advice' | 'lead' | 'discussion'
  topic: string
  batch: string
  names: string[]
  round: number
  rounds: number
  started: number
  live: Record<string, string>
}
export interface Settings {
  daily: number
  context: number
  theme: string
  session: boolean
  selected: string
  quotaLimit: number
}
export interface Extension {
  id: string
  version: string
  name: string
  description: string
  error?: string
  entries: { label: string; kind: string; text: string }[]
}
export interface Quota {
  at: number
  data: Partial<Record<Provider, { pct: number; minutes?: number; reset?: number }[]>>
}
export interface Boot {
  clientMode?: 'ask' | 'offline' | 'on'
  trajectory?: string | null
  topics: NodeInfo[]
  providers: Record<Provider, Profile>
  settings: Settings
  busy: Job[]
  usage: Usage[]
  quota: Quota
  plugins: Extension[]
  dataDir: string
}
export type Panel =
  | 'progress'
  | 'members'
  | 'tasks'
  | 'files'
  | 'scope'
  | 'terminal'
  | 'plugins'
  | 'settings'
  | 'usage'
  | 'knowledge'
  | 'review'
  | 'search'
export type Modal = (
  | { type: 'setup' }
  | { type: 'theme'; incoming?: import('./appearance').Palette }
  | { type: 'import' }
  | { type: 'memory' }
  | {
      type:
        | 'new'
        | 'edit'
        | 'review'
        | 'split'
        | 'link'
        | 'card'
        | 'detail'
        | 'quit'
        | 'pay'
        | 'confirm'
    }
) & {
  target?: string
  source?: string
  ids?: number[]
  key?: string
  card?: Card
  category?: string
  title?: string
  body?: string
  yes?: () => void
  cancel?: () => void
}
export interface Page {
  archived?: boolean
  messages: Message[]
  more: boolean
  hasBefore?: boolean
  hasAfter?: boolean
}
export interface Questions {
  questions: { id: number; body: string }[]
  hasBefore: boolean
  hasAfter: boolean
}
export interface Context {
  b: Boot
  t: Topic
  tid: string
  panel: Panel | null
  job?: Job
  open: (name: Panel | null) => void
  go: (id: string, mid?: number) => void
  modal: (m: Modal | null) => void
  sync: () => Promise<void>
  toast: (s: string) => void
  fail: (e: unknown) => void
  call: <T = unknown>(method: string, p?: Record<string, unknown>) => Promise<T>
  change: <T = unknown>(method: string, p?: Record<string, unknown>) => Promise<T>
  draft: (s: string, note?: boolean) => void
  attach: (file: string) => void
  preview: (file: FileRow) => void
}
export const Lab = createContext<Context>(null!)
export const useLab = () => useContext(Lab)
export const rpc = <T = unknown>(method: string, params: Record<string, unknown> = {}) =>
  invoke<T>('rpc', { method, params })
export const listenEngine = (fn: (evt: { event: string; payload: any }) => void) =>
  listen<{ event: string; payload: any }>('engine-event', (e) => fn(e.payload))
export const choose = (directory = false, multiple = false, extensions?: string[]) =>
  open({ directory, multiple, filters: extensions ? [{ name: '文件', extensions }] : undefined })
export const fmtTime = (s: number) =>
  new Date(s * 1000).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
export const fmtDate = (s: number) =>
  new Date(s * 1000).toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
export const number = (n: number | undefined | null) =>
  typeof n === 'number' ? n.toLocaleString('en-US') : '—'
export const size = (n: number) =>
  n < 1024
    ? n + ' B'
    : n < 1048576
      ? (n / 1024).toFixed(1) + ' KB'
      : (n / 1048576).toFixed(1) + ' MB'
export const category: Record<string, string> = {
  question: '问题',
  hypothesis: '假设',
  evidence: '证据',
  risk: '异议',
  decision: '决定',
}
export const stages: Record<string, string> = {
  open: '待办',
  doing: '进行中',
  review: '待验收',
  asking: '待答复',
  rejected: '驳回待修',
  paused: '暂停',
  done: '完成',
}
export const titles: Record<Panel, string> = {
  progress: '课题进展',
  members: '成员与模型',
  tasks: '待办清单',
  files: '课题文件',
  scope: '原子轨迹',
  terminal: '终端',
  plugins: '扩展',
  settings: '工作台设置',
  usage: '用量与额度',
  knowledge: '研究记录',
  review: '修改审阅',
  search: '搜索',
}
export const getError = (e: unknown) => (e instanceof Error ? e.message : String(e))
export const quit = () => invoke('confirm_quit')
export const requestQuit = () => invoke('request_app_quit')
