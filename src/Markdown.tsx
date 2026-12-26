import { memo, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'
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

function Markdown({ value }: { value: string }) {
  if (value.length > 50000) return <div className="plain">{value}</div>
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[
          [
            rehypeKatex,
            { strict: false, trust: false, maxExpand: 300, maxSize: 16, throwOnError: false },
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
        {value}
      </ReactMarkdown>
    </div>
  )
}
export default memo(Markdown)
