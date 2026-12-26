import { memo, useId, useMemo } from 'react'

// A decorative line study. Never a plot of the user's data.
export const Contours = memo(function Contours({ seed = '' }: { seed?: string }) {
  const id = 'plate' + useId().replace(/[^a-zA-Z0-9]/g, '')
  const curves = useMemo(() => {
    const phase = [...seed].reduce((v, s) => (v * 31 + s.codePointAt(0)!) % 113, 0) / 113
    return Array.from({ length: 25 }, (_, i) => {
      const t = i / 24
      const a = 149 - t * 90,
        b = 23 + t * 16
      const tilt = (t - 0.53) * 0.65 + 0.14 * Math.cos(phase * 5)
      return (
        Array.from({ length: 105 }, (_, j) => {
          const th = (j / 104) * 2 * Math.PI
          const u = a * Math.cos(th),
            v =
              b * Math.sin(th) +
              Math.cos(th * 2 + phase * 2 + t) * 9 +
              Math.sin(3 * th + phase * 2) * (1 - t) * 6
          const x = 176 + u * Math.cos(tilt) - v * Math.sin(tilt) + 22 * Math.sin(t * 4 + phase * 3)
          const y = 70 + u * Math.sin(tilt) * 0.72 + v * Math.cos(tilt) - 9 * t
          return (j ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1)
        }).join('') + 'Z'
      )
    })
  }, [seed])
  return (
    <svg aria-hidden className="contours" viewBox="0 0 360 142" fill="none">
      <defs>
        <linearGradient id={id} x1="0" x2="1" y1="0" y2="0.36">
          <stop stopColor="var(--orbit-ink)" stopOpacity=".38" />
          <stop offset=".48" stopColor="var(--blue)" />
          <stop offset="1" stopColor="var(--orbit-shade)" stopOpacity=".72" />
        </linearGradient>
      </defs>
      <g stroke="var(--blue)" strokeWidth=".65" opacity=".42">
        <path d="M16 71H344M183 10V136" strokeDasharray="2 5" />
        <path d="M41 67v8m-4-4h8m258-25v8m-4-4h8M99 104v8m-4-4h8" />
      </g>
      <g stroke={'url(#' + id + ')'}>
        {curves.map((d, i) => (
          <path
            key={i}
            d={d}
            opacity={i % 6 === 0 ? 0.94 : 0.56}
            strokeWidth={i % 6 === 0 ? 1.05 : 0.64}
          />
        ))}
      </g>
      <g fill="var(--blue)">
        <circle cx="183" cy="71" r="3.5" />
        <circle cx="183" cy="71" r="9" opacity=".12" />
        <circle cx="66" cy="71" r="2.3" />
        <circle cx="286" cy="97" r="2" />
      </g>
    </svg>
  )
})
