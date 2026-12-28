import { FontButton } from './FontPicker'
import { fileManager, windows } from './desktop'
import { useEffect, useState } from 'react'
import { version as appVersion } from '../package.json'
import {
  ChevronRight,
  FolderOpen,
  RefreshCw,
  Plus,
  RotateCcw,
  Import,
  Gauge,
  Unplug,
} from 'lucide-react'
import { fmtTime, fmtDate, type Member, type Provider, number, useLab, requestQuit } from './api'
import { Badge, Blank, IconButton, Toggle } from './bits'
import { useSurface } from './appearance'

function ConnectClients() {
  const { modal } = useLab()
  return (
    <button className="list-btn" onClick={() => modal({ type: 'setup' })}>
      <Unplug size={16} />
      连接 AI
      <div className="fill" />
      <small>检测、安装与登录</small>
      <ChevronRight size={15} />
    </button>
  )
}

export function Members() {
  const { t, b, change, call, toast, fail, sync, modal, open } = useLab()
  const [editing, pick] = useState<Member>()
  const [refreshing, setBusy] = useState(false)
  function extra(k: Provider) {
    const profile = b.providers[k]
    return {
      id: '',
      topic: t.id,
      name: profile.name + (t.members.filter((m) => m.provider === k).length + 1),
      model: profile.model,
      effort: profile.effort,
      provider: k,
      enabled: k === 'deepseek' ? 0 : 1,
    }
  }
  function edit(p: Partial<Member>) {
    if (editing) pick({ ...editing, ...p })
  }
  const provider = editing && b.providers[editing.provider]
  if (editing && provider)
    return (
      <>
        <div className="subhead">{editing.id ? '编辑成员' : '新成员'}</div>
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault()
            void change('member', { ...editing, id: editing.id || undefined })
              .then(() => {
                pick(undefined)
                toast('已更新成员。')
              })
              .catch(fail)
          }}
        >
          {!editing.id && (
            <label>
              通道
              <select
                value={editing.provider}
                onChange={(e) => pick(extra(e.target.value as Provider))}
              >
                {Object.entries(b.providers).map(([k, p]) => (
                  <option key={k} value={k}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            名称
            <input
              value={editing.name}
              onChange={(e) => edit({ name: e.target.value })}
              maxLength={32}
            />
          </label>
          <label>
            模型
            <select
              value={provider.models.includes(editing.model) ? editing.model : ''}
              onChange={(e) => edit({ model: e.target.value })}
            >
              {provider.models.map((x) => (
                <option key={x} value={x}>
                  {x}
                </option>
              ))}
              <option value="">自定义型号…</option>
            </select>
          </label>
          <input
            placeholder="官方客户端接受的模型 ID"
            aria-label="型号"
            value={editing.model}
            onChange={(e) => edit({ model: e.target.value })}
          />
          {['gpt', 'claude'].includes(editing.provider) && (
            <label>
              思考强度
              <select value={editing.effort} onChange={(e) => edit({ effort: e.target.value })}>
                {['', 'low', 'medium', 'high', 'xhigh', 'max'].map((e) => (
                  <option key={e} value={e}>
                    {e || '客户端默认'}
                  </option>
                ))}
              </select>
            </label>
          )}
          <small>
            型号和档位以您的订阅和客户端为准。变更后从课题记录重新建立上下文。每个成员有独立会话。
          </small>
          <Toggle
            label={provider.api ? '启用付费 API' : '启用成员'}
            help={
              !provider.available
                ? windows && provider.api
                  ? '在 Windows 用户环境变量中设置 DEEPSEEK_API_KEY 并重开工作台。'
                  : '尚未检测到本机通道。'
                : provider.api
                  ? '每次发送前会再次确认。'
                  : undefined
            }
            on={!!editing.enabled}
            change={(v) => edit({ enabled: Number(v) })}
          />
          <div className="line">
            <button type="button" className="secondary" onClick={() => pick(undefined)}>
              返回
            </button>
            <div className="fill" />
            <button type="submit" className="primary">
              保存
            </button>
          </div>
        </form>
        {editing.id && (
          <button
            className="list-btn"
            onClick={() => modal({ type: 'memory', target: editing.id })}
          >
            成员备忘
            <div className="fill" />
            <ChevronRight size={15} />
          </button>
        )}
        {editing.id && (
          <button
            className="list-btn"
            onClick={() =>
              modal({
                type: 'confirm',
                title: '为 ' + editing.name + ' 重开会话？',
                body: '保留工作台原文，下次按当前目标、置顶与近期资料重新开始。',
                yes: () =>
                  void change('reset', { id: editing.id })
                    .then(() => {
                      pick(undefined)
                      toast('下次使用新会话。')
                    })
                    .catch(fail),
              })
            }
          >
            <RotateCcw size={15} />
            下次换新会话
          </button>
        )}
      </>
    )
  return (
    <>
      <ConnectClients />
      <div className="subhead">
        本课题 · {t.members.filter((m) => m.enabled).length} 位启用
        <div className="fill" />
        <IconButton
          label="重新检测客户端"
          onClick={() => {
            setBusy(true)
            void call('refresh')
              .then(() => sync())
              .catch(fail)
              .finally(() => setBusy(false))
          }}
        >
          <RefreshCw className={refreshing ? 'spin' : ''} />
        </IconButton>
      </div>
      {t.members.map((m) => {
        const p = b.providers[m.provider]
        return (
          <button key={m.id} className="member-tile" onClick={() => pick(m)}>
            <Badge name={m.name} provider={m.provider} />
            <span>
              <b>{m.name}</b>
              <small>
                {m.model} {m.effort && '· ' + m.effort}
              </small>
            </span>
            <div className="fill" />
            <small className={m.enabled && p.available ? 'green' : ''}>
              {!m.enabled ? '停用' : p.available ? (p.api ? 'API' : '已检测') : '未检测'}
            </small>
            <ChevronRight size={14} />
          </button>
        )
      })}
      <button className="secondary full" onClick={() => pick(extra('gpt'))}>
        <Plus size={15} />
        添加成员
      </button>
      <small className="note">
        “已检测”仅表示客户端已安装。GPT 使用 Codex，Claude 使用 Claude Code，Gemini 使用
        Antigravity。请在各自的官方客户端登录。
        {windows && '如在外部安装后未检测到，请完全退出并重开工作台。'}
      </small>
      <button className="list-btn" onClick={() => open('usage')}>
        <Gauge size={16} />
        查看本地用量与缓存
        <ChevronRight size={14} />
      </button>
    </>
  )
}

interface CallRow {
  id: string
  provider: Provider
  name: string
  model: string
  state: string
  started: number
  ended: number
  chars: number
  resumed: boolean
  inp: number
  output: number
  cached: number
  title: string
}
export function Account({ version }: { version: number }) {
  const { b, t, call, sync, fail, open } = useLab()
  const [all, set] = useState(true)
  const [loading, wait] = useState(false)
  const [rows, history] = useState<CallRow[]>([])
  const stats = all ? b.usage : t.usage
  useEffect(() => {
    void call<CallRow[]>('usage').then(history).catch(fail)
  }, [version])
  return (
    <>
      <div className="subhead">
        本机今日 · {stats.reduce((a, r) => a + r.calls, 0)} 次调用
        <div className="fill" />
        <button onClick={() => set(!all)}>{all ? '只看本课题' : '全部课题'}</button>
      </div>
      {stats.length === 0 && <Blank>今天还没有调用。</Blank>}
      {stats.map((s) => {
        const ratio =
          s.cached != null && s.input != null && s.input > 0
            ? Math.round((100 * s.cached) / s.input)
            : null
        return (
          <section className="tool-card" key={s.provider}>
            <div className="line">
              <b>{b.providers[s.provider].name}</b>
              <div className="fill" />
              <small>
                {s.calls} 次 · {s.resumed} 次接续
              </small>
            </div>
            <div className="numbers">
              <div>
                输入<b>{number(s.input)}</b>
              </div>
              <div>
                缓存<b>{number(s.cached)}</b>
              </div>
              <div>
                输出<b>{number(s.output)}</b>
              </div>
            </div>
            {ratio !== null && (
              <>
                <progress className="meter" max="100" value={ratio} />
                <small>缓存命中 {ratio}%</small>
              </>
            )}
            {s.unmetered > 0 && <small>{s.unmetered} 次未报告完整用量</small>}
          </section>
        )
      })}
      <small className="note">
        单位为 token。输入包含缓存读取，未报告的项不计入；订阅配额按各家实际规则扣减。
      </small>
      <div className="subhead">
        订阅用量 · CodexBar
        <div className="fill" />
        <button
          onClick={() => {
            wait(true)
            void call('quota')
              .then(() => sync())
              .catch(fail)
              .finally(() => wait(false))
          }}
          disabled={loading}
        >
          {loading ? '读取中…' : '刷新'}
        </button>
      </div>
      {Object.entries(b.quota.data).map(([key, windows]) => (
        <div key={key} className="tool-card">
          <b>{b.providers[key as Provider]?.name}</b>
          {windows?.map((w, i) => (
            <div key={i} className="quota-window">
              <div className="line">
                <small>
                  {w.minutes === 300 ? '5 小时' : w.minutes === 10080 ? '每周' : '窗口'}
                </small>
                <div className="fill" />
                {w.reset && w.reset * 1000 < Date.now() ? '待刷新' : w.pct + '% 已用'}
              </div>
              <progress value={w.pct} max={100} className="meter" />
              {w.reset && (
                <small>
                  {fmtDate(w.reset)} {fmtTime(w.reset)} 重置
                </small>
              )}
            </div>
          ))}
        </div>
      ))}
      <small>
        {b.quota.at
          ? '最后刷新 ' + fmtDate(b.quota.at) + ' ' + fmtTime(b.quota.at)
          : '按需读取账号配额，需要安装 CodexBar。'}
      </small>
      <button className="list-btn" onClick={() => open('settings')}>
        设置用量上限
        <ChevronRight size={14} />
      </button>
      <div className="subhead">全部课题 · 最近调用</div>
      {rows.map((r) => (
        <div className="history" key={r.id}>
          <div className="line">
            <b>{r.name}</b>
            <small>{r.resumed ? '接续' : '新会话'}</small>
            <div className="fill" />
            <small>{fmtTime(r.started)}</small>
          </div>
          <small>
            {r.title} · {r.model} ·{' '}
            {r.state === 'ok' ? '已完成' : r.state === 'running' ? '进行中' : '未完成'}
          </small>
          <small>
            递交 {number(r.chars)} 字 · 输入 {number(r.inp)} · 缓存 {number(r.cached)} · 输出{' '}
            {number(r.output)}
          </small>
        </div>
      ))}
    </>
  )
}

function ValueField({
  label,
  k,
  min,
  max,
}: {
  label: string
  k: 'daily' | 'context' | 'quotaLimit'
  min: number
  max: number
}) {
  const { b, change, fail } = useLab()
  const [value, set] = useState(String(b.settings[k]))
  function save() {
    if (Number(value) !== b.settings[k])
      void change('settings', { key: k, value: Number(value) }).catch((e) => {
        set(String(b.settings[k]))
        fail(e)
      })
  }
  return (
    <label className="numeric">
      {label}
      <input
        type="number"
        min={min}
        max={max}
        value={value}
        onChange={(e) => set(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
        }}
      />
    </label>
  )
}
export function General() {
  const { b, call, change, fail, open, modal } = useLab()
  const { palette, shown } = useSurface()
  const save = (key: string, value: string | boolean) =>
    void change('settings', { key, value }).catch(fail)
  return (
    <>
      <button className="appear-row" onClick={() => modal({ type: 'theme' })}>
        <span className="swatch" aria-hidden>
          <i />
          <i />
          <i />
        </span>
        <span>
          外观与主题
          <small>
            {shown.current === 'auto' ? '跟随系统 · ' : ''}
            {palette.name} · 正文 {shown.readingSize} px
          </small>
        </span>
        <div className="fill" />
        <ChevronRight size={16} />
      </button>
      <FontButton />
      <ConnectClients />
      <div className="subhead">上下文</div>
      <button className="list-btn" onClick={() => modal({ type: 'memory' })}>
        个人说明
        <div className="fill" />
        <small>可选 · 跨课题</small>
        <ChevronRight size={15} />
      </button>
      <Toggle
        label="接续成员会话"
        help="会话按成员和课题分开。至多 8 次调用或闲置 1 小时后重建。客户端的长期记忆另行生效。"
        on={b.settings.session}
        change={(v) => save('session', v)}
      />
      <ValueField label="历史资料字数上限" k="context" min={3000} max={48000} />
      <small className="note">
        优先递交修订、异议和指定编号。成员备忘和个人说明计入上限。用「关键词」找回稀有原文。课题说明、附件与客户端提示另计。
      </small>
      <div className="subhead">预算</div>
      <ValueField label="每日调用上限（次）" k="daily" min={0} max={10000} />
      <ValueField label="订阅用量保护（%）" k="quotaLimit" min={0} max={100} />
      <small className="note">
        0 表示不设限。订阅保护依赖 CodexBar，未能确认有效读数时将暂停该通道，DeepSeek API 除外。
      </small>
      <button className="list-btn" onClick={() => open('usage')}>
        用量与额度
        <ChevronRight size={15} />
      </button>
      <button className="list-btn" onClick={() => open('members')}>
        模型与通道
        <ChevronRight size={15} />
      </button>
      <div className="subhead">本地数据</div>
      <button className="list-btn" onClick={() => modal({ type: 'import' })}>
        <Import size={16} />
        导入课题
      </button>
      <button className="list-btn" onClick={() => void call('reveal.home').catch(fail)}>
        <FolderOpen size={16} />在{fileManager}中打开
      </button>
      <small className="note path">{b.dataDir}</small>
      <small>
        关闭窗口后讨论和终端继续。
        {windows ? '从系统托盘菜单或工作台设置退出。' : '用 ⌘Q 退出。'}
        迁移前请退出并复制整个数据目录。
      </small>
      <div className="subhead">AILab · {appVersion}</div>
      {windows && (
        <button className="list-btn" onClick={() => void requestQuit().catch(fail)}>
          退出 AILab
        </button>
      )}
    </>
  )
}
