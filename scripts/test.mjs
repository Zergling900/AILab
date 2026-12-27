import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const win = process.platform === 'win32'
const local = win ? '.local/venv/Scripts/python.exe' : '.local/venv/bin/python3'
const python = process.env.AILAB3_TEST_PYTHON || (existsSync(local) ? local : win ? 'python' : 'python3')
const home = mkdtempSync(join(tmpdir(), 'ailab3-unittest-'))
try {
  const env = { ...process.env }
  for (const key of Object.keys(env)) {
    if (/^(AILAB3_|CODEX_|CLAUDE_|ANTHROPIC_|DEEPSEEK_|GEMINI_|GOOGLE_|OPENAI_|PYTHON)/i.test(key)) {
      delete env[key]
    }
  }
  Object.assign(env, {
    HOME: home,
    USERPROFILE: home,
    LOCALAPPDATA: join(home, 'Local'),
    APPDATA: join(home, 'Roaming'),
    PYTHONUTF8: '1',
  })
  const result = spawnSync(python, ['-X', 'utf8', '-B', '-m', 'unittest', 'discover', '-s', 'tests'], {
    stdio: 'inherit',
    env,
  })
  if (result.error) console.error(result.error.message)
  process.exitCode = result.status ?? 1
} finally {
  rmSync(home, { recursive: true, force: true, maxRetries: 2 })
}
