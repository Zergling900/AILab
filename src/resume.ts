import type { Boot, FileRow, Panel } from './api'

// Only local display state. No text, operations, permissions, CLI handles,
// terminal processes or attachments belong in these bookmarks.
type Desk = { topic: string; panel: Panel | null; sidebar: boolean; width: number }
const panels: Panel[] = [
  'progress',
  'members',
  'tasks',
  'files',
  'plugins',
  'settings',
  'usage',
  'knowledge',
  'review',
  'search',
]
const key = (b: Boot, name: string, topic = '') =>
  'ailab/view-v1/' + JSON.stringify([b.dataDir, name, topic])
function read<T>(k: string): T | undefined {
  try {
    return JSON.parse(localStorage.getItem(k) || 'null') ?? undefined
  } catch {
    return undefined
  }
}
function remember(k: string, state?: unknown) {
  try {
    if (state === undefined) localStorage.removeItem(k)
    else localStorage.setItem(k, JSON.stringify(state))
  } catch {
    /* Storage is optional. Never stop an edit to remember a position. */
  }
}
export function desk(b: Boot): Desk | undefined {
  const r = read<Desk>(key(b, 'desk'))
  if (!r || !b.topics.some((t) => t.id === r.topic)) return
  return {
    topic: r.topic,
    panel: r.panel && panels.includes(r.panel) ? r.panel : null,
    sidebar: r.sidebar !== false,
    width: Number.isFinite(r.width) ? Math.round(Math.min(850, Math.max(320, r.width))) : 396,
  }
}
export function saveDesk(b: Boot, state: Desk) {
  remember(key(b, 'desk'), {
    ...state,
    panel: state.panel && panels.includes(state.panel) ? state.panel : null,
  })
}

export type Place = {
  anchor: number
  offset: number
  top: number
  last: number
  count: number
  historic: boolean
  open: number[]
}
const positive = (n: number) => Number.isSafeInteger(n) && n > 0
export function chatPlace(b: Boot, id: string) {
  const v = read<Place>(key(b, 'chat', id))
  if (
    !v ||
    !positive(v.anchor) ||
    !positive(v.last) ||
    v.last >= Number.MAX_SAFE_INTEGER ||
    v.last < v.anchor ||
    !positive(v.count) ||
    v.count > 80 ||
    !Number.isFinite(v.top) ||
    v.top < 0 ||
    !Number.isFinite(v.offset)
  )
    return
  return {
    ...v,
    historic: v.historic === true,
    open: Array.isArray(v.open) ? v.open.filter(positive).slice(0, 80) : [],
  }
}
export function saveChatPlace(b: Boot, id: string, place?: Place) {
  remember(key(b, 'chat', id), place)
}

// Only presentation preferences. The arrays keep recent exceptions to the
// fold policy and the selected reply IDs, never the questions or answers.
export type Reading = { all: boolean; open: number[]; closed: number[]; picks: number[] }
export function reading(b: Boot, id: string): Reading {
  const v = read<Reading>(key(b, 'reading', id))
  const ids = (a: unknown) => (Array.isArray(a) ? a.filter(positive).slice(-256) : [])
  return { all: v?.all === true, open: ids(v?.open), closed: ids(v?.closed), picks: ids(v?.picks) }
}
export function saveReading(b: Boot, id: string, state: Reading) {
  remember(key(b, 'reading', id), state)
}
export function measureChat(
  el: HTMLElement,
  last: number,
  count: number,
  historic: boolean,
): Place | undefined {
  const top = el.getBoundingClientRect().top
  const groups = Array.from(el.querySelectorAll<HTMLElement>('[data-group]'))
  const row = groups.find((node) => node.getBoundingClientRect().bottom > top) || groups.at(-1)
  if (!row) return
  return {
    anchor: Number(row.dataset.group),
    offset: row.getBoundingClientRect().top - top,
    top: el.scrollTop,
    last,
    count,
    historic,
    open: [],
  }
}
export function alignChat(el: HTMLElement, place: Place) {
  const row = el.querySelector<HTMLElement>('[data-group="' + place.anchor + '"]')
  el.scrollTop = row
    ? Math.max(
        0,
        el.scrollTop +
          row.getBoundingClientRect().top -
          el.getBoundingClientRect().top -
          place.offset,
      )
    : place.top
}

type Cursor = { path: string; head: number; top: number; left: number }
export function fileAction(f: FileRow) {
  if (/\.(md3|cub|cube|xyz)$/i.test(f.path)) return 'preview'
  if (
    f.size > 384000 ||
    /\.(pdf|png|jpe?g|gif|webp|zip|gz|np[yz]|hdf5|h5|tiff?|docx?|xlsx?|bin)$/i.test(f.path)
  )
    return 'locate'
  return 'edit'
}
export function filePlace(b: Boot, id: string, files: FileRow[]) {
  const v = read<Cursor>(key(b, 'file', id))
  // Never use a localStorage value to request an unknown path.
  const file = v && files.find((f) => f.path === v.path)
  if (!file || file.external || fileAction(file) !== 'edit' || !v) return
  if (![v.head, v.top, v.left].every((n) => Number.isFinite(n) && n >= 0)) return
  return v
}
export function saveFilePlace(b: Boot, id: string, cursor?: Cursor) {
  remember(key(b, 'file', id), cursor)
}

type DraftView = { recipients: string[]; caret: number; scroll: number }
export function composerPlace(b: Boot, id: string) {
  const value = read<DraftView>(key(b, 'compose', id))
  if (
    !value ||
    !Array.isArray(value.recipients) ||
    value.recipients.length > 8 ||
    !value.recipients.every((m) => typeof m === 'string') ||
    !Number.isSafeInteger(value.caret) ||
    value.caret < 0 ||
    !Number.isFinite(value.scroll) ||
    value.scroll < 0
  )
    return
  return value
}
export function saveComposerPlace(b: Boot, id: string, view?: DraftView) {
  remember(key(b, 'compose', id), view)
}
export function treePlace(b: Boot) {
  const value = read<{ folded: Record<string, boolean>; top: number }>(key(b, 'tree'))
  const folded = Object.fromEntries(
    b.topics.flatMap((t) =>
      typeof value?.folded?.[t.id] === 'boolean' ? [[t.id, value.folded[t.id]]] : [],
    ),
  )
  return {
    folded: folded as Record<string, boolean>,
    top: value && Number.isFinite(value.top) ? Math.max(0, value.top) : 0,
  }
}
export function saveTree(b: Boot, folded: Record<string, boolean>, top: number) {
  remember(key(b, 'tree'), { folded, top })
}
