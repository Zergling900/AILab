// @vitest-environment jsdom
import { afterEach, it, expect, vi } from 'vitest'
import { cleanup, render, fireEvent, screen } from '@testing-library/react'
import { Lab, type Context } from '../src/api'
import Drawer from '../src/Drawer'
import rawManifest from '../plugins/studio.evidence.json?raw'
import { PluginGuide } from '../src/PluginGuide'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
it('opens the embedded reference on demand and copies a standalone sample only on click', async () => {
  const copy = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error('denied'))
  vi.stubGlobal('navigator', { clipboard: { writeText: copy } })
  const { container } = render(<PluginGuide />)
  const open = screen.getByText('插件开发指南')
  expect(container.querySelector('pre')).toBeNull()
  fireEvent.click(open)
  const title = await screen.findByText('从第一份清单开始', {}, { timeout: 5000 })
  fireEvent.click(title)
  const section = title.closest('details')!
  const code = section.querySelector('pre code')!.textContent!
  expect(JSON.parse(code)).toEqual(JSON.parse(rawManifest))
  expect(copy).not.toHaveBeenCalled()
  expect(container.querySelector('script,img,iframe,a,form')).toBeNull()
  const button = section.querySelector('button')!
  fireEvent.click(button)
  await screen.findByText('已复制')
  expect(copy).toHaveBeenCalledWith(code)
  fireEvent.click(button)
  await screen.findByText('请选中下方文字手动复制')
  expect(section.querySelector('pre code')!.textContent).toBe(code)
  fireEvent.click(open)
  expect(open.closest('details')!.open).toBe(false)
})

it('uses the real extension panel and distinguishes an immediate task from the two draft actions', async () => {
  const manifest = JSON.parse(rawManifest)
  const draft = vi.fn(),
    open = vi.fn(),
    change = vi.fn().mockResolvedValue(undefined),
    call = vi.fn()
  const value = { b: { plugins: [manifest] }, draft, open, change, call } as unknown as Context
  render(
    <Lab.Provider value={value}>
      <Drawer type="plugins" version={1} dirty={() => {}} />
    </Lab.Provider>,
  )
  expect(screen.getByText('插件开发指南')).toBeTruthy()
  const [panel, prompt, note, task] = manifest.entries
  expect(screen.getByText(panel.text)).toBeTruthy()
  expect(screen.queryByRole('button', { name: panel.label })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: prompt.label }))
  expect(draft).toHaveBeenCalledWith(prompt.text, false)
  fireEvent.click(screen.getByRole('button', { name: note.label }))
  expect(draft).toHaveBeenCalledWith(note.text, true)
  expect(change).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: task.label }))
  expect(change).toHaveBeenCalledExactlyOnceWith('task.add', { title: task.text })
  await vi.waitFor(() => expect(open).toHaveBeenCalledWith('tasks'))
  expect(draft).toHaveBeenCalledTimes(2)
  expect(call).not.toHaveBeenCalled()
})
