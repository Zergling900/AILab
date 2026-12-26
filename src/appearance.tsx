import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  type ReactNode,
} from 'react'
import { getError, rpc } from './api'
import cobalt from '../themes/builtin/cobalt.adatom-theme.json'
import sienna from '../themes/builtin/sienna.adatom-theme.json'
import nocturne from '../themes/builtin/nocturne.adatom-theme.json'
import orchid from '../themes/builtin/orchid.adatom-theme.json'

export type Colors = Record<'surface' | 'quiet' | 'ink' | 'muted' | 'brand' | 'onBrand' | 'tint', string>
export interface Palette {
  schema: 'adatom.theme.v1'
  id: string
  name: string
  version: string
  author?: string
  mode: 'light' | 'dark'
  colors: Colors
  radius?: number
  readingFont?: 'system' | 'serif'
}
export interface Appearance {
  current: string
  readingSize: number
  editorSize: number
  installed: Palette[]
}
export type Library = Appearance & { revision: string; invalid: number }
export const presets: Record<string, Palette> = {
  light: cobalt as Palette,
  paper: sienna as Palette,
  dark: nocturne as Palette,
  violet: orchid as Palette,
}
export const original = { current: 'auto', readingSize: 16, editorSize: 13 }
export const empty: Appearance = { ...original, installed: [] }
export function current(p: Appearance, night: boolean) {
  return (
    (Object.hasOwn(presets, p.current)
      ? presets[p.current]
      : p.installed.find((x) => x.id === p.current)) ?? presets[night ? 'dark' : 'light']
  )
}

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
function mix(base: string, ink: string, amount: number) {
  const b = channels(ink)
  return (
    '#' +
    channels(base)
      .map((v, i) =>
        Math.round(v + (b[i] - v) * amount)
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  )
}
function luminance(hex: string) {
  const [r, g, b] = channels(hex)
    .map((x) => x / 255)
    .map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
export function contrast(a: string, b: string) {
  const x = luminance(a),
    y = luminance(b)
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

// Keep status text legible across the three declared surfaces.
function legible(t: Palette, day: string, night: string) {
  const dark = t.mode === 'dark',
    c = t.colors
  const seed = dark ? night : day
  for (let i = 0; i <= 16; i++) {
    const candidate = mix(seed, dark ? '#ffffff' : '#000000', i / 16)
    if ([c.surface, c.quiet, c.tint].every((bg) => contrast(candidate, bg) >= 4.5)) return candidate
  }
  return c.ink
}
export function pigments(t: Palette) {
  const c = t.colors,
    dark = t.mode === 'dark'
  const health = legible(t, '#11705b', '#78d9ba')
  const mutedRed = legible(t, '#ad343c', '#ff9997')
  const amber = legible(t, '#8a4a12', '#ffc07a')
  const iris = legible(t, '#5744ae', '#c7bbff')
  const rust = legible(t, '#a54219', '#ffad88')
  const ocean = legible(t, '#1457ae', '#9cc6ff')
  // A blend of two valid light colors can be considerably darker than either endpoint.
  const textColors = [c.ink, c.muted, c.brand, health, mutedRed, amber, iris, rust, ocean]
  const backing = (desired: string, fallback: string) =>
    textColors.every((fg) => contrast(fg, desired) >= 4.5) ? desired : fallback
  return {
    surface: c.surface,
    canvas: c.quiet,
    bar: c.quiet,
    wash: backing(mix(c.surface, c.quiet, 0.65), c.quiet),
    text: c.ink,
    ink: c.ink,
    muted: c.muted,
    hint: c.muted,
    blue: c.brand,
    accent: c.brand,
    'on-brand': c.onBrand,
    tint: c.tint,
    selection: c.tint,
    hover: backing(mix(c.surface, c.tint, 0.78), c.tint),
    stroke: mix(c.surface, c.ink, dark ? 0.16 : 0.13),
    outline: mix(c.surface, c.ink, dark ? 0.28 : 0.21),
    focus: mix(c.surface, c.brand, 0.58),
    ok: health,
    notice: amber,
    danger: mutedRed,
    attention: backing(mix(c.surface, amber, 0.095), c.quiet),
    'tone-jade': health,
    'tone-iris': iris,
    'tone-rust': rust,
    'tone-ocean': ocean,
    'orbit-ink': mix(c.brand, health, 0.5),
    'orbit-shade': mix(c.brand, mutedRed, 0.27),
  }
}

export function terminalStyle(t: Palette) {
  const c = t.colors
  const red = legible(t, '#b03341', '#ff969d')
  const green = legible(t, '#116844', '#71dbad')
  const yellow = legible(t, '#825110', '#f3c282')
  const blue = legible(t, '#2451af', '#91bdff')
  const magenta = legible(t, '#87409a', '#dea0f6')
  const cyan = legible(t, '#036776', '#78d7e5')
  return {
    background: c.quiet,
    foreground: c.ink,
    cursor: c.brand,
    cursorAccent: c.onBrand,
    selectionBackground: c.brand,
    selectionForeground: c.onBrand,
    black: c.ink,
    red,
    green,
    yellow,
    blue,
    magenta,
    cyan,
    white: c.ink,
    brightBlack: c.muted,
    brightRed: red,
    brightGreen: green,
    brightYellow: yellow,
    brightBlue: blue,
    brightMagenta: magenta,
    brightCyan: cyan,
    brightWhite: c.ink,
  }
}

// The same immutable manifest is used across all size-only adjustments.
const derived = new WeakMap<Palette, ReturnType<typeof pigments>>()
export function paint(root: HTMLElement, t: Palette, p: Appearance) {
  root.dataset.appearance = t.mode
  root.dataset.palette = t.id
  const colors = derived.get(t) ?? pigments(t)
  derived.set(t, colors)
  for (const [name, value] of Object.entries(colors)) root.style.setProperty('--' + name, value)
  root.style.setProperty('--corner', (t.radius ?? 7) + 'px')
  root.style.setProperty('--read-size', p.readingSize + 'px')
  root.style.setProperty('--code-size', p.editorSize + 'px')
  root.style.setProperty(
    '--read-font',
    t.readingFont === 'serif'
      ? '"Iowan Old Style", "Songti SC", "STSong", Georgia, serif'
      : 'var(--sans)',
  )
}

interface Surface {
  night: boolean
  base?: Library
  shown: Appearance
  palette: Palette
  problem: string
  reload: () => void
  preview: (p?: Appearance) => void
  accept: (p: Library) => void
}
const Studio = createContext<Surface>({
  night: false,
  shown: empty,
  palette: presets.light,
  problem: '',
  reload: () => {},
  preview: () => {},
  accept: () => {},
})
export const useSurface = () => useContext(Studio)

export function AppearanceHost({ children }: { children: ReactNode }) {
  const [night, system] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches)
  const [base, accept] = useState<Library>()
  const [trial, preview] = useState<Appearance>()
  const [problem, warn] = useState('')
  const [attempt, again] = useState(0)
  const reload = useCallback(() => again((n) => n + 1), [])
  useEffect(() => {
    const m = matchMedia('(prefers-color-scheme: dark)')
    const sync = () => system(m.matches)
    m.addEventListener('change', sync)
    sync()
    return () => m.removeEventListener('change', sync)
  }, [])
  useEffect(() => {
    let live = true
    warn('')
    void rpc<Library>('theme.catalog')
      .then((v) => {
        if (live) accept(v)
      })
      .catch((e) => {
        if (live) warn(getError(e))
      })
    return () => {
      live = false
    }
  }, [attempt])
  const shown = trial ?? base ?? empty,
    palette = current(shown, night)
  useLayoutEffect(() => {
    paint(document.documentElement, palette, shown)
  }, [shown, palette])
  return (
    <Studio.Provider value={{ night, base, shown, palette, problem, reload, preview, accept }}>
      {children}
    </Studio.Provider>
  )
}
