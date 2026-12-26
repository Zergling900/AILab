import { useId, useMemo, type ReactNode } from 'react'
import { Check, ChevronLeft, LoaderCircle, Sparkles, X } from 'lucide-react'
import { useLab, type Provider, type Panel, titles } from './api'
import logo from '../src-tauri/icons/mark.svg'

export function IconButton({
  label,
  children,
  active,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { label: string; active?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={'icon-btn ' + (active ? 'active ' : '') + (rest.className || '')}
    >
      {children}
    </button>
  )
}
export function Badge({
  name,
  provider,
  small = false,
}: {
  name: string
  provider?: Provider
  small?: boolean
}) {
  const glyph =
    provider === 'gemini' ? (
      <Sparkles size={small ? 14 : 17} />
    ) : provider === 'claude' ? (
      '✳'
    ) : provider === 'gpt' ? (
      'G'
    ) : provider === 'deepseek' ? (
      'D'
    ) : (
      name.slice(0, 1).toUpperCase()
    )
  return (
    <span aria-hidden className={'badge ' + (provider || 'local') + (small ? ' small' : '')}>
      {glyph}
    </span>
  )
}
export function Mark({ width = 28 }: { width?: number }) {
  return <img src={logo} alt="" width={width} height={width} draggable={false} />
}
export function Blank({ children }: { children: ReactNode }) {
  return <div className="blank">{children}</div>
}
export function PanelHeader({
  title,
  back,
  extra,
}: {
  title: Panel
  back?: () => void
  extra?: ReactNode
}) {
  const { open } = useLab()
  return (
    <header className="tool-heading">
      {back && (
        <IconButton label="返回" onClick={back}>
          <ChevronLeft />
        </IconButton>
      )}
      <h3>{titles[title]}</h3>
      <div className="fill" />
      {extra}
      <IconButton label="关闭侧栏" onClick={() => open(null)}>
        <X />
      </IconButton>
    </header>
  )
}
export function Loading() {
  return (
    <span className="loading">
      <LoaderCircle className="spin" size={16} /> 载入中
    </span>
  )
}
export function Toggle({
  label,
  on,
  change,
  help,
}: {
  label: string
  on: boolean
  change: (on: boolean) => void
  help?: string
}) {
  return (
    <button type="button" role="switch" aria-checked={on} className="toggle" onClick={() => change(!on)}>
      <span>
        {label}
        {help && <small>{help}</small>}
      </span>
      <i>{on && <Check size={10} />}</i>
    </button>
  )
}

// The same continuous curves are rendered on both light and dark surfaces.
export function Wave() {
  const id = useId().replaceAll(':', '')
  const curves = useMemo(
    () =>
      Array.from({ length: 36 }, (_, i) => {
        const phase = i / 35
        return Array.from({ length: 129 }, (_, j) => {
          const x = j / 128
          const envelope = Math.sin(Math.PI * x) ** 1.4
          const y =
            82 +
            envelope *
              (Math.sin(x * 9.8 + phase * 2.35 - 1.9) * (43 + 17 * phase) +
                14 * Math.cos(x * 14 - phase * 2.2) +
                phase * 26 -
                8)
          return (j ? 'L' : 'M') + (x * 520).toFixed(1) + ' ' + y.toFixed(1)
        }).join(' ')
      }),
    [],
  )
  return (
    <svg className="wave" viewBox="0 0 520 170" fill="none" aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" x2="1" y1="0" y2="0">
          <stop stopColor="var(--orbit-ink)" stopOpacity="0" />
          <stop offset=".23" stopColor="var(--orbit-ink)" />
          <stop offset=".52" stopColor="var(--blue)" />
          <stop offset=".78" stopColor="var(--orbit-shade)" />
          <stop offset="1" stopColor="var(--orbit-shade)" stopOpacity="0" />
        </linearGradient>
      </defs>
      {curves.map((d, i) => (
        <path
          key={i}
          d={d}
          stroke={'url(#' + id + ')'}
          strokeWidth={i % 9 === 0 ? 1.15 : 0.72}
          opacity={0.48 + i / 105}
        />
      ))}
      {[
        [100, 60],
        [157, 115],
        [266, 29],
        [314, 42],
        [393, 91],
        [423, 55],
      ].map(([x, y], i) => (
        <g key={x} fill={i < 2 ? 'var(--orbit-ink)' : i < 4 ? 'var(--blue)' : 'var(--orbit-shade)'}>
          <circle cx={x} cy={y} r={i % 2 ? 7 : 4.5} opacity=".11" />
          <circle cx={x} cy={y} r={i % 2 ? 2.7 : 1.8} />
        </g>
      ))}
    </svg>
  )
}
