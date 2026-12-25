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

type Props = { preset?: { s?: string; file?: string; note?: boolean; tick: number }; sent: () => void }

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

export default function Composer({ preset, sent }: Props) {
  const { b, t, job, open, modal, toast, fail, call, sync } = useLab()
  const k = 'draft-' + t.id
  const candidates = t.members.filter((m) => m.enabled && b.providers[m.provider]?.available)
  const [ids, select] = useState<string[]>(() => {
    const current = localStorage.getItem('recipient-' + t.id)
    return [candidates.find((m) => m.id === current)?.id || candidates[0]?.id || ''].filter(Boolean)
  })
  const [text, set] = useState(() => localStorage.getItem(k) || '')
  const [files, attach] = useState<string[]>([])
  const [note, notes] = useState(() => localStorage.getItem('local-' + k) === '1')
  const [auto, allow] = useState(false)
  const [rounds, repeat] = useState(1)
  const [menu, show] = useState('')
  const [busy, wait] = useState(false)
  const area = useRef<HTMLTextAreaElement>(null)
  const locked = useRef(false)
  const composing = useRef(false)
  const { tokens, unknown } = address(text, t.members)
  const named = t.members.filter((m) => tokens.includes(m.name.toLowerCase()))
  const all = tokens.some((x) => ['all', '全部', '全体', '所有人'].includes(x))
  const picked = t.members.filter((m) => m.enabled && ids.includes(m.id))
  const recipients = all ? t.members.filter((x) => x.enabled) : named.length ? named : picked
  const multi = recipients.length > 1
  const disabled = recipients.find((m) => !m.enabled || !b.providers[m.provider]?.available)
  const paid = recipients.some((m) => m.provider === 'deepseek')
  const turns = multi ? rounds : 1
  const direct = auto && !multi && !note
  const label = note
    ? '笔记'
    : unknown
      ? '检查点名'
      : recipients.length === 1
        ? recipients[0].name
        : multi
          ? recipients.length + ' 人讨论'
          : '选择成员'
  useEffect(() => {
    if (!preset) return
    if (preset.file) {
      const f = preset.file
      attach((fs) => (fs.includes(f) ? fs : fs.length < 5 ? [...fs, f] : fs))
      notes(false)
    } else if (preset.s !== undefined) {
      set((s) => (s ? s + '\n' + preset.s : preset.s || ''))
      notes(!!preset.note)
    }
    area.current?.focus()
  }, [preset])
  useEffect(() => {
    try {
      if (note) localStorage.setItem('local-' + k, '1')
      else localStorage.removeItem('local-' + k)
      localStorage.setItem(k, text)
    } catch {
      toast('草稿暂时无法保留，请留意保存。')
    }
    const a = area.current
    if (a) {
      a.style.height = 'auto'
      a.style.height = Math.min(166, Math.max(52, a.scrollHeight)) + 'px'
    }
  }, [text, k, note])
  useEffect(() => {
    if (multi || note) allow(false)
  }, [multi, note])
  function choose(m: Member) {
    const enabled = ids.includes(m.id)
    const next = enabled ? ids.filter((i) => i !== m.id) : [...ids, m.id]
    select(next)
    notes(false)
    if (next.length === 1) localStorage.setItem('recipient-' + t.id, next[0])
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
        rounds: note ? 1 : turns,
        note,
        files: note ? [] : files,
        paid: paying,
      })
      localStorage.removeItem(k)
      set('')
      attach([])
      allow(false)
      repeat(1)
      if (note) notes(false)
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
                : '提出问题、请成员修改文件，或在开头用 @ 点名…'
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
            {label}
            <ChevronDown size={13} />
          </button>
          <IconButton label="附上课题文本" onClick={() => open('files')}>
            <Paperclip />
          </IconButton>
          <div className="fill" />
          {multi && !note && (
            <span className="hint">
              {turns} 轮 · 最多 {recipients.length * turns} 次
            </span>
          )}
          {!multi && !note && (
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
                        disabled={!b.providers[m.provider]?.available}
                      >
                        <Badge name={m.name} provider={m.provider} small />
                        <b>{m.name}</b>
                        <span className="tiny">
                          {b.providers[m.provider]?.available
                            ? m.model + (m.effort ? ' · ' + m.effort : '')
                            : '未找到客户端'}
                        </span>
                        <div className="fill" />
                        {ids.includes(m.id) && !note && <Check />}
                      </button>
                    ))}
                  <hr />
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
                  {(all || named.length > 0) && <small>消息开头的 @ 点名优先。</small>}
                </>
              ) : multi ? (
                <>
                  <b>同一轮独立阅读，下一轮交流</b>
                  <div className="segments">
                    {[1, 2, 3].map((n) => (
                      <button
                        key={n}
                        className={rounds === n ? 'on' : ''}
                        onClick={() => {
                          repeat(n)
                          show('')
                        }}
                      >
                        {n} 轮
                      </button>
                    ))}
                  </div>
                  <small>只剩一位有补充时提前结束。修改先审阅。</small>
                </>
              ) : (
                <>
                  <Toggle label="本轮允许直接修改" on={auto} change={allow} />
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
            : (files.length ? '附上的文本将发给所选模型' : '引用原文 #编号　现状 K编号　任务 T编号') +
              '　·　Shift ↵ 换行'}
      </div>
    </div>
  )
}
