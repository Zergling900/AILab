import type rehypeKatex from 'rehype-katex'

type Tree = Parameters<ReturnType<typeof rehypeKatex>>[0]
type Equation = { raw: string; tex: string; display: boolean }

// Markdown consumes \( as an escape and GFM splits |x| into table cells.
// Keep complete formulae together before parsing, then insert *text* children
// for the existing KaTeX pass. Neither Markdown nor TeX becomes raw HTML.
const token =
  /^[> \t]*(~{3,}|`{3,}).*$|`+|\\[\\$`]|\\[()[\]]|\\(begin|end)\{([a-zA-Z]+\*?)\}|\$+|^[ \t]*$/gm
const standalone =
  /^(?:(?:equation|align|alignat|gather|[pbBvV]?matrix)\*?|aligned|alignedat|gathered|split|smallmatrix|d?array|d?r?cases)$/
const maxLength = 8192
const maxItems = 128
const endings: Record<string, string> = { '\\(': '\\)', '\\[': '\\]', $: '$', $$: '$$' }

function protect(value: string, plain: boolean) {
  const equations: Equation[] = []
  // URL-safe, so a marker inside a Markdown destination can be restored too.
  let salt = 0
  const occupied = new Set(value.match(/AILabMath\d+X/g))
  while (occupied.has('AILabMath' + salt + 'X')) salt++
  const prefix = 'AILabMath' + salt + 'X'
  let source = ''
  let copied = 0
  let fence = ''
  let ticks = ''
  let open: { start: number; left: string; right: string } | undefined
  const save = (start: number, end: number, tex = '', display = false) => {
    source += value.slice(copied, start) + prefix + equations.length + 'Z'
    equations.push({ raw: value.slice(start, end), tex, display })
    copied = end
  }
  function reset() {
    // Keep a partially streamed delimiter visible even if Markdown would
    // discard its escape. A later paragraph can still contain valid math.
    if (open?.left === '\\(' || open?.left === '\\[') save(open.start, open.start + 2)
    open = undefined
  }
  for (const m of value.matchAll(token)) {
    // Limit work on long imports and save any remaining text literally.
    if (equations.length >= maxItems) {
      save(copied, value.length)
      return { source, equations, prefix }
    }
    const [part, run, edge, env] = m
    const pos = m.index!
    if (fence) {
      if (run?.startsWith(fence) && part.trimEnd().endsWith(run)) fence = ''
      continue
    }
    if (run || !part.trim()) {
      reset()
      ticks = ''
      fence = run || ''
      continue
    }
    if (part[0] === '`') {
      reset()
      if (!ticks || ticks === part) ticks = ticks ? '' : part
      continue
    }
    if (ticks) continue
    if (open && pos - open.start > maxLength && part !== open.right) reset()
    if (open && part === open.right) {
      const body = value.slice(open.start + open.left.length, pos)
      const end = pos + part.length
      // A price like "$10 to $20" must not consume the next expression.
      if (
        part === '$' &&
        (/^\s/.test(body) !== /\s$/.test(body) ||
          /[\r\n]/.test(body) ||
          /\d/.test(value[end] || ''))
      ) {
        reset()
      } else {
        let tex = env ? value.slice(open.start, end) : body
        if (!plain && tex.includes('\n')) {
          // GFM strips the quote marker on the first line. Do the same for
          // the continuation lines that are now protected from Markdown.
          const line = value.slice(value.lastIndexOf('\n', open.start - 1) + 1, open.start)
          const quote = line.match(/^[ \t]*(?:>[ \t]*)+/)?.[0]
          if (quote) tex = tex.replaceAll('\n' + quote, '\n')
        }
        tex = tex.trim()
        save(open.start, end, tex, !!env || part === '$$' || part === '\\]')
        open = undefined
        continue
      }
    }
    if (
      open &&
      (part === open.left ||
        (open.left === '$' && (part === '$$' || part === '\\[' || part === '\\(')))
    )
      reset()
    if (open || (env && !standalone.test(env))) continue
    const right = edge === 'begin' ? '\\end{' + env + '}' : endings[part]
    if (right) open = { start: pos, left: part, right }
  }
  reset()
  return { source: source + value.slice(copied), equations, prefix }
}

export function mathInput(value: string, plain: boolean) {
  const { source, equations, prefix } = protect(value, plain)
  const marker = new RegExp(prefix + '(\\d+)Z', 'g')
  const original = (s: string) => s.replace(marker, (all, i) => equations[i]?.raw ?? all)

  // Apply a single bound to all forms, including Markdown's math fences.
  const restore = () => (tree: Tree) => {
    let count = 0
    let remaining = maxLength * 2
    const canRender = (tex: string) => {
      if (!tex || tex.length > maxLength || tex.length > remaining || count >= maxItems)
        return false
      count++
      remaining -= tex.length
      return true
    }
    function insert(nodes: Tree['children'], verbatim = false) {
      for (let i = 0; i < nodes.length; i++) {
        const node = nodes[i]
        if (node.type === 'element') {
          if (
            node.tagName === 'code' &&
            Array.isArray(node.properties.className) &&
            node.properties.className.includes('language-math')
          ) {
            const content = node.children[0]
            if (content?.type !== 'text' || !canRender(content.value))
              node.properties.className = []
          }
          const autoLink =
            node.tagName === 'a' &&
            node.children[0]?.type === 'text' &&
            node.children[0].value === node.properties.href
          for (const key of ['href', 'title', 'alt', 'src']) {
            const s = node.properties[key]
            if (typeof s === 'string' && s.includes(prefix)) node.properties[key] = original(s)
          }
          insert(
            node.children,
            verbatim || autoLink || node.tagName === 'code' || node.tagName === 'pre',
          )
        } else if (node.type === 'text' && node.value.includes(prefix)) {
          const pieces: Tree['children'] = []
          let start = 0
          for (const m of node.value.matchAll(marker)) {
            const eq = equations[Number(m[1])]
            if (!eq) continue
            if (m.index! > start)
              pieces.push({ type: 'text', value: node.value.slice(start, m.index) })
            pieces.push(
              verbatim || !canRender(eq.tex)
                ? { type: 'text', value: eq.raw }
                : {
                    type: 'element',
                    tagName: 'code',
                    properties: { className: [eq.display ? 'math-display' : 'math-inline'] },
                    children: [{ type: 'text', value: eq.tex }],
                  },
            )
            start = m.index! + m[0].length
          }
          if (start < node.value.length)
            pieces.push({ type: 'text', value: node.value.slice(start) })
          nodes.splice(i, 1, ...pieces)
          i += pieces.length - 1
        }
      }
    }

    if (plain) tree.children = [{ type: 'text', value: source }]
    if (equations.length || source.includes('math')) insert(tree.children)
  }
  return { source: plain ? '' : source, restore, hasMath: equations.some((eq) => !!eq.tex) }
}
