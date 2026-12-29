import { memo, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { mathInput } from './math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'
import './math.css'
import { useLab } from './api'

function Link({ href, children }: { href?: string; children?: ReactNode }) {
  const { call, fail, t, go } = useLab()
  const anchor = /^#([1-9]\d{0,14})$/.exec(href || '')
  if (anchor)
    return (
      <button
        className="text-link source-jump"
        title={'回到原文 ' + href}
        onClick={() => go(t.id, Number(anchor[1]))}
      >
        {children}
      </button>
    )
  return /^https?:\/\//i.test(href || '') ? (
    <button
      className="text-link"
      onClick={() => void call('web.open', { url: href }).catch(fail)}
      title={href}
    >
      {children}
    </button>
  ) : (
    <span>{children}</span>
  )
}

function Markdown({ value, plain = false }: { value: string; plain?: boolean }) {
  const literal = plain || value.length > 50000
  if (literal && !/[\\$]/.test(value)) return <div className="plain">{value}</div>
  const math = mathInput(value, literal)
  if (literal && !math.hasMath) return <div className="plain">{value}</div>
  return (
    <div className={literal ? 'plain with-math' : 'markdown'}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[
          math.restore,
          [
            rehypeKatex,
            {
              strict: false,
              trust: false,
              maxExpand: 300,
              maxSize: 16,
              errorColor: 'var(--danger)',
            },
          ],
        ]}
        skipHtml
        components={{
          img: ({ alt }) => <small>[图片 · {alt}]</small>,
          a: Link,
          table: ({ children }) => (
            <div className="table-scroll">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {math.source}
      </ReactMarkdown>
    </div>
  )
}
export default memo(Markdown)
