/** Orthographic quick look. Original coordinates remain unchanged. */
type Vec = [number, number, number]
type Cell = { hasBox: boolean; origin: Vec; a: Vec; b: Vec; c: Vec }
type Voxel = { data: string; dims: Vec; signed: boolean }
export type Dataset = {
  type: string
  atoms: [number, number, number, number][]
  atomCount: number
  frameCount: number
  frameIndex: number
  comment?: string
  title?: string
  box?: Cell
  bonds: number[]
  volume?: Voxel
}
export type Camera = { rx: number; ry: number; zoom: number }
const colors: Record<number, string> = {
  1: '#e7eefa',
  2: '#ffd16d',
  5: '#ff9984',
  6: '#778eac',
  7: '#667dff',
  8: '#f27073',
  14: '#d0acee',
  26: '#d28c7a',
  74: '#7399cb',
}
const points = new WeakMap<Voxel, string>()
export function draw(
  canvas: HTMLCanvasElement,
  d: Dataset,
  cam: Camera,
  opts: { box: boolean; bonds: boolean; level: number },
) {
  const ctx = canvas.getContext('2d')
  if (!ctx || !d.atoms.length) return
  const w = canvas.clientWidth,
    h = canvas.clientHeight
  if (w < 2 || h < 2) return
  const ratio = Math.min(2, devicePixelRatio || 1)
  canvas.width = w * ratio
  canvas.height = h * ratio
  ctx.scale(ratio, ratio)
  const c = d.box
  const valid = c && c.hasBox !== false && c.a && c.b && c.c
  function pos(a: number, b: number, z: number): Vec {
    return [0, 1, 2].map((i) => (c!.origin?.[i] || 0) + a * c!.a[i] + b * c!.b[i] + z * c!.c[i]) as Vec
  }
  const corners = valid
    ? Array.from({ length: 8 }, (_, i) => pos(i & 1, (i >> 1) & 1, (i >> 2) & 1))
    : []
  const min = [Infinity, Infinity, Infinity],
    max = [-Infinity, -Infinity, -Infinity]
  function include(p: Vec) {
    for (let i = 0; i < 3; i++) {
      min[i] = Math.min(min[i], p[i])
      max[i] = Math.max(max[i], p[i])
    }
  }
  corners.forEach(include)
  d.atoms.forEach(([, x, y, z]) => include([x, y, z]))
  const center = min.map((v, i) => (v + max[i]) / 2)
  const span = Math.max(1, Math.hypot(...max.map((v, i) => v - min[i])))
  const scale = (cam.zoom * 0.93 * Math.min(w, h)) / span
  const sy = Math.sin(cam.ry),
    cy = Math.cos(cam.ry),
    sx = Math.sin(cam.rx),
    cx = Math.cos(cam.rx)
  const project = (xyz: Vec): Vec => {
    const [x, y, z] = xyz.map((v, i) => v - center[i]),
      u = z * cy - x * sy
    return [w / 2 + scale * (x * cy + z * sy), h / 2 - scale * (y * cx - u * sx), u * cx + y * sx]
  }
  function segment(a: Vec, b: Vec) {
    ctx!.moveTo(a[0], a[1])
    ctx!.lineTo(b[0], b[1])
  }
  if (opts.box && corners.length) {
    ctx.beginPath()
    ctx.lineWidth = 1
    ctx.strokeStyle = '#91abdb87'
    corners.map(project).forEach((v, i, arr) => {
      for (const bit of [1, 2, 4]) if (!(i & bit)) segment(v, arr[i | bit])
    })
    ctx.stroke()
  }
  if (d.volume && valid) {
    const vol = d.volume
    const raw = points.get(vol) || atob(vol.data)
    points.set(vol, raw)
    const [nx, ny, nz] = vol.dims
    const step = Math.max(1, Math.ceil(raw.length / 125000)),
      r = Math.max(1.8, (scale * span) / 90)
    for (let i = 0; i < raw.length; i += step) {
      const value = vol.signed ? (raw.charCodeAt(i) - 128) / 127 : raw.charCodeAt(i) / 255
      if (Math.abs(value) < opts.level) continue
      const [x, y] = project(
        pos((i % nx) / nx, (Math.floor(i / nx) % ny) / ny, Math.floor(i / nx / ny) / nz),
      )
      ctx.fillStyle = value < 0 ? '#ffb85070' : '#57f6d581'
      ctx.fillRect(x - r * 0.5, y - r * 0.5, r, r)
    }
  }
  const skip = Math.max(1, Math.ceil(d.atoms.length / 6000))
  const atoms = d.atoms
    .filter((_, i) => i % skip === 0)
    .map(([type, x, y, z]) => ({ type, p: project([x, y, z]) }))
  if (opts.bonds && skip === 1) {
    ctx.beginPath()
    ctx.lineWidth = Math.min(2, scale * 0.11)
    ctx.strokeStyle = '#99b7df73'
    for (let i = 0; i + 1 < (d.bonds?.length || 0) && i < 120000; i += 2) {
      const a = atoms[d.bonds[i]],
        b = atoms[d.bonds[i + 1]]
      if (a && b) segment(a.p, b.p)
    }
    ctx.stroke()
  }
  atoms.sort((a, b) => a.p[2] - b.p[2])
  for (const {
    type,
    p: [x, y],
  } of atoms) {
    const r = Math.max(1.4, Math.min(scale * (type === 74 ? 0.65 : type === 2 ? 0.49 : 0.45), w / 9))
    const color = colors[type] || '#7fcfb8'
    if (r >= 3) {
      const fill = ctx.createRadialGradient(x - r * 0.28, y - r * 0.4, r * 0.02, x, y, r)
      fill.addColorStop(0, '#ffffff')
      fill.addColorStop(0.35, color)
      fill.addColorStop(1, '#273862')
      ctx.fillStyle = fill
    } else ctx.fillStyle = color
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
  }
}
