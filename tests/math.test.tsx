// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import Markdown from '../src/Markdown'
import { Lab, type Context } from '../src/api'

afterEach(cleanup)

function view(value: string, plain = false) {
  const { container } = render(
    <Lab.Provider value={{ t: { id: 'topic' } } as Context}>
      <Markdown value={value} plain={plain} />
    </Lab.Provider>,
  )
  return {
    container,
    equations: [...container.querySelectorAll('.katex annotation')].map((el) => el.textContent),
    blocks: container.querySelectorAll('.katex-display').length,
  }
}

describe('聊天中的 LaTeX', () => {
  it('中文正文中的两种行内分隔符及三种独立公式', () => {
    const { container, equations, blocks } = view(String.raw`由 \(x_i^2\) 和 $E=mc^2$ 得
\[
  \Delta E = \frac{p^2}{2m}
\]
**于是** $$p=mv$$
$$
F = ma
$$`)
    expect(equations).toEqual([
      'x_i^2',
      'E=mc^2',
      String.raw`\Delta E = \frac{p^2}{2m}`,
      'p=mv',
      'F = ma',
    ])
    expect(blocks).toBe(3)
    expect(container.querySelector('strong')?.textContent).toBe('于是')
  })

  it('独立多行推导和方程保留换行、对齐符号与下标', () => {
    const align = String.raw`\begin{align*}
E_1 &= a+b \\
E_2 &= c+d
\end{align*}`
    const equation = String.raw`\begin{equation} \int_0^1 x\,dx=\frac12 \end{equation}`
    const { container, equations, blocks } = view([align, equation].join('\n'))
    expect(equations).toEqual([align, equation])
    expect(blocks).toBe(2)
    expect(container.querySelector('.katex-error')).toBeNull()
  })

  it('竖线、尖括号、行列式与矩阵不影响 Markdown 表格分列', () => {
    const { container, equations } = view(String.raw`| 表达式 | 举例 |
| --- | --- |
| \( |x| < 2 \) | $\begin{pmatrix}1&2\\3&4\end{pmatrix}$ |`)
    expect(container.querySelectorAll('td')).toHaveLength(2)
    expect(container.querySelector('td:last-child')?.textContent).not.toContain('$')
    expect(container.querySelector('.katex-display')).toBeNull()
    expect(equations).toEqual(['|x| < 2', String.raw`\begin{pmatrix}1&2\\3&4\end{pmatrix}`])
  })

  it('只渲染正文和显式 math 块，保留行内代码、普通围栏、转义及金额', () => {
    const value = [
      '经费 $10 到 $20，另有 $3.50。',
      String.raw`转义 \$x\$、\\(a\\)、\\[b\\]。`,
      '`$z$` 和 ``\\(w\\)``',
      '```latex',
      String.raw`\[y^2\]`,
      '```',
      '~~~js',
      'const s = "$n$"',
      '~~~',
      '```math',
      'y^3',
      '```',
      '正文 $v$。',
    ].join('\n')
    const { container, equations } = view(value)
    expect(equations.map((x) => x?.trim())).toEqual(['y^3', 'v'])
    expect(container.textContent).toContain('经费 $10 到 $20，另有 $3.50。')
    expect(container.textContent).toContain(String.raw`转义 $x$、\(a\)、\[b\]。`)
    expect(container.querySelector('code.language-latex')?.textContent).toContain(
      String.raw`\[y^2\]`,
    )
  })

  it('仅附公式的普通消息不解释 Markdown、HTML 和代码，不改变换行', () => {
    const first = '# 问题\n**强调** <div>\n`$x$` 以及 '
    const { container, equations } = view(first + String.raw`\(x^2\)`, true)
    expect(equations).toEqual(['x^2'])
    expect(container.querySelector('.plain')?.textContent).toContain(first)
    expect(container.querySelector('strong, h1, code')).toBeNull()
  })

  it('公式不完整时保留原句，出错或不受信任的命令不影响后续正文', () => {
    const { container, equations } = view(String.raw`\[未完成

$$\frac{1}{$$

\(\href{javascript:alert(1)}{X}\)
$\includegraphics{https://example.invalid/figure.png}$
$\htmlClass{outside}{x}$

可读 $x+1$。`)
    expect(container.querySelector('a,img,iframe,script,.outside')).toBeNull()
    expect(container.querySelector('.katex-error')?.textContent).toContain(String.raw`\frac{1}{`)
    expect(container.querySelector('.katex-error')?.getAttribute('style')).toContain(
      'var(--danger)',
    )
    expect(container.textContent).toContain(String.raw`\[未完成`)
    expect(equations).toContain('x+1')
  })

  it('长记录保持纯文本快速路径，仍可展示结尾公式', () => {
    const { container, equations } = view('正文'.repeat(26000) + '\n$$x_n = 2$$')
    expect(equations).toEqual(['x_n = 2'])
    expect(container.querySelector('.plain')?.textContent).toContain('正文'.repeat(26000))
  })

  it('单个未配对的价格符号不吞掉后面的公式，引用段落去掉 Markdown 引导符', () => {
    const { equations, container } = view(String.raw`预算 $3.50，求 \(x\)，另有 $y$。

> 由
> \[
> a = \sqrt{2}
> \]
> 可得 \(a^2=2\)。
`)
    expect(equations).toEqual(['x', 'y', String.raw`a = \sqrt{2}`, 'a^2=2'])
    expect(container.querySelector('blockquote .katex-display svg')).toBeTruthy()
    expect(container.textContent).toContain('预算 $3.50')
  })

  it('保留普通来源链接、链接目标和缩进代码中的美元', () => {
    const { container, equations } =
      view(String.raw`[原文](#17) [资料](https://example.org/$key$) https://example.org/$other$

    \(code\) $price$

**图注** \(E_1\)
`)
    expect(container.querySelector('.source-jump')?.textContent).toBe('原文')
    expect(container.querySelector('[title="https://example.org/$key$"]')).toBeTruthy()
    expect(container.querySelector('[title="https://example.org/$other$"]')?.textContent).toBe(
      'https://example.org/$other$',
    )
    expect(container.querySelector('pre code')?.textContent).toContain(String.raw`\(code\) $price$`)
    expect(equations).toEqual(['E_1'])
  })

  it('单美元号允许对称留白，程序变量与数字区间仍可读', () => {
    const { equations, container } = view('预算 $1–$3，变量 $HOME 及 $ E = mc^2 $。')
    expect(equations).toEqual(['E = mc^2'])
    expect(container.textContent).toContain('预算 $1–$3，变量 $HOME')
  })

  it('大批量公式及超长未闭合分隔符保留可读文本且不再增加排版节点', () => {
    const { container, equations } = view(
      'AILabMath0X0Z ' + '$v$ '.repeat(133) + String.raw`\(`.repeat(10000) + '末尾',
      true,
    )
    expect(equations).toHaveLength(128)
    expect(container.textContent?.startsWith('AILabMath0X0Z')).toBe(true)
    expect(container.textContent?.endsWith('末尾')).toBe(true)
    expect(container.textContent).toContain('$v$ $v$')
  })

  it('控制一次排版的规模，长公式包括 math 围栏都可以读到原文', () => {
    const tooLong = 'x'.repeat(9000)
    const { container, equations } = view(
      ['$$' + tooLong + '$$', '```math', tooLong, '```', '短式 $x$'].join('\n'),
    )
    expect(equations).toEqual(['x'])
    expect(container.textContent).toContain('$$' + tooLong + '$$')
    expect(container.querySelector('pre code')?.textContent).toContain(tooLong)
  })

  it('普通消息中不把转义、行内代码与围栏内容视作指令', () => {
    const code = ['`$x$`', '```tex', String.raw`\(z\)`, '```', '~~~', '$w$', '~~~'].join('\n')
    const { container, equations } = view(code + '\n' + String.raw`\$m\$ 与 \[q\]`, true)
    expect(container.textContent).toContain(code)
    expect(equations).toEqual(['q'])
  })
})
