// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { invoke } from '@tauri-apps/api/core'
import { due, Updates, UpdateNotice } from '../src/Updates'
vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn() }))
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
  localStorage.clear()
})
it('requires opt-in, checks at most daily, and tolerates clock changes', () => {
  const day = 86_400_000
  expect(due(false, undefined, day)).toBe(false)
  expect(due(true, undefined, day)).toBe(true)
  expect(due(true, day, 2 * day - 1)).toBe(false)
  expect(due(true, day, 2 * day)).toBe(true)
  expect(due(true, day + 1, day)).toBe(true)
})
it('coalesces checks, never installs automatically and distinguishes an offline result', async () => {
  vi.stubGlobal('__TAURI_INTERNALS__', {})
  render(
    <>
      <Updates />
      <UpdateNotice />
    </>,
  )
  expect(invoke).not.toHaveBeenCalled()
  vi.mocked(invoke).mockResolvedValueOnce({ latest: '90.10.1', newer: true, download: true })
  const button = screen.getByRole('button', { name: '检查更新' })
  fireEvent.click(button)
  fireEvent.click(button)
  const download = await screen.findByRole('button', { name: '下载安装包' })
  expect(invoke).toHaveBeenCalledTimes(1)
  fireEvent.click(download)
  expect(invoke).toHaveBeenLastCalledWith('open_release', { download: '90.10.1' })
  const auto = screen.getByRole('checkbox')
  fireEvent.click(auto)
  await act(async () => {
    window.dispatchEvent(new Event('focus'))
  })
  expect(invoke).toHaveBeenCalledTimes(2)
  fireEvent.click(auto)
  vi.mocked(invoke).mockRejectedValueOnce('离线，请重试')
  fireEvent.click(button)
  await waitFor(() => expect(screen.getByText('离线，请重试')).toBeTruthy())
  expect(screen.queryByText('没有更高的正式版本。')).toBeNull()
  expect(screen.queryByText('下载安装包')).toBeNull()
})
