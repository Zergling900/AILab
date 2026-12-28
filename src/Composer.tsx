import { composerPlace, saveComposerPlace } from './resume'
import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  Check,
  ChevronDown,
  FileText,
  Paperclip,
  SlidersHorizontal,
  Square,
  Users,
  X,
  PenLine,
  NotebookPen,
} from 'lucide-react'
import { useLab, type Member } from './api'
import { Badge, IconButton, Toggle } from './bits'

type Props = {
  preset?: {
    member?: string
    s?: string
    file?: string
    note?: boolean
    tick: number
  }
  sent: () => void
  onNote?: (value: boolean) => void
}

function address(text: string, members: Member[]) {
  let rest = text.trimStart()
  const names = [...members.map((m) => m.name.toLowerCase()), 'all', '所有人', '全体', '全部'].sort(
    (a, b) => b.length - a.length,
  )
  const tokens: string[] = []
  while (rest.startsWith('@')) {
    const raw = rest.match(/^@([\p{Letter}\p{Number}_.-]+)/u)?.[1].toLowerCase() || ''
    const name = names.includes(raw)
      ? raw
      : names.find(
          (k) =>
            /^[a-z0-9_.-]+$/.test(k) &&
            raw.startsWith(k) &&
            /^[\u3400-\u9fff]/.test(raw.slice(k.length)),
        )
    if (!name) return { tokens, unknown: true }
    tokens.push(name)
    rest = rest.slice(name.length + 1).replace(/^[ \t,，、]+/, '')
  }
  return { tokens, unknown: false }
}

export default function Composer({ preset, sent, onNote }: Props) {
  const { b, t, job, open, modal, toast, fail, call, sync } = useLab()
  const k = 'draft-' + t.id
  const candidates = t.members.filter((m) => m.enabled && b.providers[m.provider]?.available)
  const localOnly = b.clientMode === 'offline' || (b.clientMode === 'on' && !candidates.length)
  const [saved] = useState(() => (localStorage.getItem(k) ? composerPlace(b, t.id) : undefined))
  const [ids, select] = useState<string[]>(() => {
    if (saved) {
      // Never turn a partially disconnected group into a different audience.
      return saved.recipients.every((id) => candidates.some((m) => m.id === id))
        ? saved.recipients
        : []
    }
    const current = localStorage.getItem('recipient-' + t.id)
    // Never redirect a follow-up to another provider just because a client went offline.
    if (current) return candidates.some((m) => m.id === current) ? [current] : []
    return candidates.length ? [candidates[0].id] : []
  })
  const [text, set] = useState(() => localStorage.getItem(k) || '')
  const [files, attach] = useState<string[]>([])
  const [note, notes] = useState(() => localStorage.getItem('local-' + k) === '1')
  const [authorized, allow] = useState('')
  const [rounds, repeat] = useState(0)
  const [menu, show] = useState('')
  const [busy, wait] = useState(false)
  const area = useRef<HTMLTextAreaElement>(null)
  const resume = useRef(saved)
  function checkpoint() {
    const el = area.current
    if (!el) return
    saveComposerPlace(
      b,
      t.id,
      el.value
        ? { recipients: ids, caret: el.selectionStart, scroll: Math.max(0, el.scrollTop) }
        : undefined,
    )
  }
  const locked = useRef(false)
  const composing = useRef(false)
  useEffect(() => onNote?.(note), [note, onNote])
  useEffect(() => {
    // A queued question must never turn into a local note, or vice versa, on rescan.
    if (
      localOnly &&
      !ids.length &&
      !text &&
      !files.length &&
      !localStorage.getItem('recipient-' + t.id)
    )
      notes(true)
  }, [localOnly, ids.length, files.length, text, t.id])
  const { tokens, unknown } = address(text, t.members)
  const enabled = t.members.filter((m) => m.enabled)
  const named = tokens.flatMap((token) => {
    const member = t.members.find((m) => m.name.toLowerCase() === token)
    return member ? [member] : enabled
  })
  const picked = ids.flatMap((id) => enabled.filter((m) => m.id === id))
  const recipients = tokens.length ? [...new Set(named)] : picked
  const multi = recipients.length > 1
  const together = multi && !note && rounds === 0
  const audience = recipients.map((m) => m.name)
  const preview = together
    ? audience[0] + ' 主答 · ' + audience.slice(1).join('、') + ' 先独立核对'
    : audience.join('、') + (rounds > 1 ? ' 互评' : ' 各自答复')
  const disabled = recipients.find((m) => !m.enabled || !b.providers[m.provider]?.available)
  const paid = recipients.some((m) => m.provider === 'deepseek')
  const turns = multi ? Math.max(1, rounds) : 1
  const sole = !unknown && !note && !multi ? recipients[0]?.id : undefined
  const direct = !!sole && authorized === sole
  const label = note
    ? '笔记'
    : unknown
      ? '检查点名'
      : recipients.length === 1
        ? recipients[0].name
        : multi
          ? recipients.length + (together ? ' 人协作' : ' 人讨论')
          : '选择成员'
  useEffect(() => {
    if (!preset) return
    if (preset.member) {
      if (text.trim() || files.length) {
        toast('已保留当前草稿和收件人，请在输入框左下角手动选择成员。')
        return
      }
      if (!candidates.some((m) => m.id === preset.member)) return
      select([preset.member])
      allow('')
      notes(false)
      localStorage.setItem('recipient-' + t.id, preset.member)
    } else if (preset.file) {
      if (note) {
        toast('笔记仅保存在本机。要发送附件，请先切换到对话。')
        return
      }
      const f = preset.file
      attach((fs) => (fs.includes(f) ? fs : fs.length < 5 ? [...fs, f] : fs))
    } else if (preset.s !== undefined) {
      set((s) => (s ? s + '\n' + preset.s : preset.s || ''))
      if (preset.note) notes(true)
    }
    area.current?.focus()
  }, [preset])
  useEffect(() => {
    try {
      if (note) localStorage.setItem('local-' + k, '1')
      else localStorage.removeItem('local-' + k)
      localStorage.setItem(k, text)
    } catch {
      window.dispatchEvent(new Event('draft-storage-failed'))
      toast('草稿暂时无法保留，请留意保存。')
    }
    const a = area.current
    if (a) {
      a.style.height = 'auto'
      a.style.height = Math.min(166, Math.max(52, a.scrollHeight)) + 'px'
      if (resume.current) {
        const head = Math.min(a.value.length, resume.current.caret)
        a.setSelectionRange(head, head)
        a.scrollTop = resume.current.scroll
        resume.current = undefined
      }
      checkpoint()
    }
  }, [text, k, note, ids])
  useEffect(() => {
    if (!direct) allow('')
    if (note) attach([])
  }, [direct, note])
  function choose(m: Member) {
    const enabled = ids.includes(m.id)
    const next = note ? [m.id] : enabled ? ids.filter((i) => i !== m.id) : [...ids, m.id]
    select(next)
    notes(false)
    if (!tokens.length && next.length === 1) localStorage.setItem('recipient-' + t.id, next[0])
  }
  async function submit(paying = false) {
    if (busy || locked.current || job || !text.trim() || composing.current) return
    if (!note && unknown) {
      toast('请核对开头点名的成员，名称后可加空格。')
      show('who')
      return
    }
    if (!note && recipients.length > 8) {
      toast('每轮最多邀请 8 位成员，请缩小范围。')
      return
    }
    if (!note && disabled) {
      toast('请在成员设置检查 ' + disabled.name + ' 的启用状态和客户端。')
      open('members')
      return
    }
    if (!note && !recipients.length) {
      show('who')
      return
    }
    if (!note && paid && !paying) {
      modal({
        type: 'pay',
        title: '确认使用 DeepSeek API',
        body:
          '本次将通过付费 API 向 DeepSeek 发送课题上下文和所附文本。计划调用 ' +
          recipients.filter((m) => m.provider === 'deepseek').length * turns +
          ' 次。',
        yes: () => void submit(true),
      })
      return
    }
    locked.current = true
    wait(true)
    show('')
    try {
      await call('send', {
        body: text,
        recipients: note ? [] : recipients.map((m) => m.id),
        previewed: true,
        auto: direct,
        lead: together ? recipients[0].id : undefined,
        rounds: note ? 1 : turns,
        note,
        files: note ? [] : files,
        paid: paying,
      })
      set('')
      attach([])
      allow('')
      repeat(0)
      if (!note) select([recipients[0].id])
      try {
        localStorage.removeItem(k)
        if (!note) localStorage.setItem('recipient-' + t.id, recipients[0].id)
      } catch {
        toast('消息已发送，当前设备无法记住这次选择。')
      }
      if (note && !localOnly) notes(false)
      await sync()
      sent()
    } catch (e) {
      fail(e)
    } finally {
      locked.current = false
      wait(false)
      area.current?.focus()
    }
  }
  return (
    <div className="composer-box">
      <div className="composer">
        {multi && !note && (
          <div className="address-preview">
            <span>{preview}</span>
            <span>{paid ? '含付费 API · ' : ''}修改先审阅</span>
          </div>
        )}
        {files.length > 0 && !note && (
          <div className="attached">
            {files.map((f) => (
              <button title={f} key={f} onClick={() => attach(files.filter((x) => x !== f))}>
                <FileText size={13} />
                <span>{f}</span>
                <X size={12} />
              </button>
            ))}
          </div>
        )}
        <textarea
          aria-label="输入消息"
          ref={area}
          onSelect={checkpoint}
          onScroll={checkpoint}
          rows={1}
          value={text}
          maxLength={18000}
          spellCheck={false}
          disabled={busy}
          onCompositionStart={() => (composing.current = true)}
          onCompositionEnd={() => (composing.current = false)}
          onKeyDown={(e) => {
            if (
              e.key === 'Enter' &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing &&
              e.nativeEvent.keyCode !== 229 &&
              !composing.current
            ) {
              e.preventDefault()
              void submit()
            }
          }}
          onChange={(e) => set(e.target.value)}
          placeholder={
            note
              ? '写下本机笔记…'
              : job
                ? '可以先写下一个问题…'
                : '直接说想做什么，或在开头用 @ 邀请成员…'
          }
        />
        <div className="compose-bar">
          <button
            className={'who ' + (menu === 'who' ? 'active' : '')}
            onClick={() => show(menu === 'who' ? '' : 'who')}
            title="选择成员或仅记录"
          >
            {note ? (
              <NotebookPen size={15} />
            ) : multi ? (
              <Users size={15} />
            ) : recipients[0] ? (
              <Badge small provider={recipients[0].provider} name={label} />
            ) : null}
            <span className="recipient-name">{label}</span>
            <ChevronDown size={13} />
          </button>
          {localOnly && (
            <button className="text-link" onClick={() => modal({ type: 'setup' })}>
              连接 AI
            </button>
          )}
          <IconButton label="附上课题文本" disabled={note} onClick={() => open('files')}>
            <Paperclip />
          </IconButton>
          <div className="fill" />
          {multi && !note && (
            <span className="hint">
              {together
                ? '计划 ' + recipients.length + ' 次'
                : turns + ' 轮 · 最多 ' + recipients.length * turns + ' 次'}
            </span>
          )}
          {sole && (
            <button className={'policy ' + (direct ? 'direct' : '')} onClick={() => show('access')}>
              {direct ? (
                <>
                  <PenLine size={14} />
                  本轮可改
                </>
              ) : (
                <>
                  <SlidersHorizontal size={14} />
                  先审阅
                </>
              )}
            </button>
          )}
          {multi && !note && (
            <IconButton label="讨论轮数" onClick={() => show('access')}>
              <SlidersHorizontal />
            </IconButton>
          )}
          {job ? (
            <IconButton
              label="停止讨论"
              className="send stop"
              onClick={() =>
                void call('stop')
                  .then(() => toast('正在停止…'))
                  .catch(fail)
              }
            >
              <Square fill="currentColor" size={13} />
            </IconButton>
          ) : (
            <IconButton
              label={note ? '保存笔记' : '发送'}
              className="send"
              disabled={!text.trim() || busy}
              onClick={() => void submit()}
            >
              {note ? <Check /> : <ArrowUp />}
            </IconButton>
          )}
        </div>
        {menu && (
          <>
            <div className="catch" onClick={() => show('')} />
            <section className={'menu compose-menu menu-' + menu}>
              {menu === 'who' ? (
                <>
                  <div className="menu-caption">
                    本次发给
                    <span className="fill" />
                    <button
                      disabled={localOnly || (!!tokens.length && !note)}
                      onClick={() => {
                        select(candidates.filter((m) => m.provider !== 'deepseek').map((m) => m.id))
                        notes(false)
                      }}
                    >
                      可用订阅
                    </button>
                  </div>
                  {t.members
                    .filter((m) => m.enabled)
                    .map((m) => (
                      <button
                        key={m.id}
                        onClick={() => choose(m)}
                        disabled={
                          (!note && tokens.length > 0) || !b.providers[m.provider]?.available
                        }
                      >
                        <Badge name={m.name} provider={m.provider} small />
                        <b>{m.name}</b>
                        <span className="tiny">
                          {b.providers[m.provider]?.available
                            ? m.model + (m.effort ? ' · ' + m.effort : '')
                            : '未找到客户端'}
                        </span>
                        <div className="fill" />
                        {together && m === recipients[0] && <span className="tiny">主答</span>}
                        {recipients.includes(m) && !note && <Check />}
                      </button>
                    ))}
                  <hr />
                  {!localOnly && (
                    <button
                      onClick={() => {
                        show('')
                        modal({ type: 'setup' })
                      }}
                    >
                      连接 AI
                    </button>
                  )}
                  <button
                    onClick={() => {
                      notes(true)
                      show('')
                    }}
                  >
                    <NotebookPen />
                    仅记笔记
                    <div className="fill" />
                    {note && <Check />}
                  </button>
                  <button
                    onClick={() => {
                      show('')
                      open('members')
                    }}
                  >
                    <Users />
                    管理成员与模型
                  </button>
                  <small>
                    {tokens.length
                      ? '请直接编辑开头的 @ 名单，首位主答。'
                      : '多人默认由首位主答。下一条只发给首位。'}
                  </small>
                </>
              ) : multi ? (
                <>
                  <b>答复方式</b>
                  <div className="segments">
                    {[0, 1, 2, 3].map((n) => (
                      <button
                        key={n}
                        className={rounds === n ? 'on' : ''}
                        onClick={() => {
                          repeat(n)
                          show('')
                        }}
                      >
                        {['一份答复', '各自答', '2 轮', '3 轮'][n]}
                      </button>
                    ))}
                  </div>
                  <small>
                    一份答复由首位汇总，保留每个人的原话。多轮从第二轮开始互评。下一条只发给首位。
                  </small>
                </>
              ) : (
                <>
                  <Toggle
                    label="本轮允许直接修改"
                    on={direct}
                    change={(on) => allow(on && sole ? sole : '')}
                  />
                  <small>
                    仅用于下一条单人消息。可更新本课题、任务、新文件和附上的文本。研究状态仍需确认。不会向终端输入命令。
                  </small>
                </>
              )}
            </section>
          </>
        )}
      </div>
      <div className="caption">
        {note
          ? '本机笔记 · 仅在引用或置顶时发给成员'
          : job
            ? '讨论进行中 · 关闭窗口后继续'
            : (files.length
                ? '所选成员可读附件'
                : multi
                  ? '下一条只发给 ' + audience[0]
                  : '回车发送') + '　·　Shift ↵ 换行'}
      </div>
    </div>
  )
}
