import type { Message, NodeInfo } from './api'

// The tree is already in bootstrap. Use only its counters to decide whether
// to refresh. The engine is still the authority on which records are visible.
export function feedStamp(topic: string, nodes: NodeInfo[] = []) {
  const children = new Map<string, string[]>()
  for (const n of nodes) {
    if (n.relation !== 'merge' || !n.parent) continue
    const list = children.get(n.parent) || []
    list.push(n.id)
    children.set(n.parent, list)
  }
  const scope = new Set([topic])
  for (const id of scope) for (const child of children.get(id) || []) scope.add(child)
  let count = 0
  for (const n of nodes) if (scope.has(n.id)) count += n.count + n.inherited
  return { scope: [...scope].sort().join('/'), count }
}

// A view over the immutable, bounded page. No inferred authors or joins across topics.
export type Turn = { id: number; question?: Message; rows: Message[] }

export function isQuestion(r: Message) {
  return (
    (r.kind === 'user' && !(r.meta.legacy && r.meta.kind === 'system')) ||
    (r.kind === 'archive' && r.meta.imported?.format === '对话' && r.author === '我')
  )
}

function followsTranscript(q: Message, last: Message, next: Message) {
  if (q.topic !== next.topic || next.kind !== 'archive') return false
  const a = last.meta.imported,
    b = next.meta.imported
  return (
    a?.format === '对话' &&
    b?.format === '对话' &&
    a.name === b.name &&
    a.title === b.title &&
    a.url === b.url &&
    b.index === a.index + 1
  )
}

export function groupTurns(items: Message[]): Turn[] {
  const groups: Turn[] = []
  const requests = new Map<string, Turn>()
  const legacy = new Map<string, Turn>()
  for (const r of items) {
    const batch = r.meta.batch && JSON.stringify([r.topic, r.meta.batch])
    if (isQuestion(r)) {
      const group = { id: r.id, question: r, rows: [] }
      groups.push(group)
      if (batch) requests.set(batch, group)
      if (r.meta.legacy && r.origin != null) legacy.set(r.topic, group)
      else legacy.delete(r.topic)
      continue
    }
    const prev = groups.at(-1)
    const old = legacy.get(r.topic)
    if (
      batch &&
      (r.meta.part || r.meta.member || r.kind === 'answer') &&
      ['answer', 'skip', 'error'].includes(r.kind)
    ) {
      // Other topics can finish in between replies. Attach only using the recorded batch.
      const group = requests.get(batch)
      if (group) group.rows.push(r)
      else {
        const orphan = { id: r.id, rows: [r] }
        groups.push(orphan)
        requests.set(batch, orphan)
      }
    } else if (
      old?.question?.origin != null &&
      r.kind === 'archive' &&
      r.meta.legacy &&
      r.meta.kind === 'say' &&
      !r.meta.op &&
      r.meta.refs?.includes(old.question.origin)
    ) {
      // AILab2 has no batch IDs. Require an explicit reference to the last
      // human prompt in this topic. Task events keep their place in the log.
      old.rows.push(r)
    } else if (
      prev?.question &&
      followsTranscript(prev.question, prev.rows.at(-1) || prev.question, r)
    ) {
      prev.rows.push(r)
    } else {
      groups.push({ id: r.id, rows: [r] })
    }
  }
  return groups
}

export function contains(turn: Turn, id: number) {
  return turn.id === id || turn.rows.some((r) => r.id === id)
}

export type Reply = {
  author: string
  round: number
  lead: boolean
  row?: Message
  member?: string
}
export function orderedReplies(turn: Turn, drafting: Reply[] = []): Reply[] {
  const names = turn.question?.meta.to || []
  const order = (r: Reply) =>
    r.lead ? -1 : names.includes(r.author) ? names.indexOf(r.author) : names.length
  return turn.rows
    .map<Reply>((row) => ({
      row,
      author: row.author,
      round: row.meta.round || 1,
      lead: row.meta.part === 'lead',
      member: row.meta.member,
    }))
    .concat(drafting)
    .sort((a, b) => a.round - b.round || order(a) - order(b))
}

export function defaultReply(replies: Reply[]) {
  const latest = replies.filter((r) => r.round === replies.at(-1)?.round)
  return (
    latest.find((r) => r.lead && r.row?.kind === 'answer') ||
    latest.find((r) => r.lead && !r.row) ||
    latest.find((r) => r.row?.kind === 'answer') ||
    latest.find((r) => !r.row) ||
    latest[0]
  )
}

export function questionLabel(body: string) {
  return body.slice(0, 160).trim().replace(/\s+/g, ' ') || '查看问题'
}
