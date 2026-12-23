import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdir, writeFile } from 'node:fs/promises'
import { dirname } from 'node:path'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { test as base, expect } from '@playwright/test'

export const test = base.extend<{ localLab: string }>({
  localLab: async ({ request }, use, info) => {
    const python = process.env.SWARMLAB_E2E_PYTHON ?? (process.platform === 'win32'
      ? '../backend/.venv/Scripts/python.exe'
      : '../backend/.venv/bin/python')
    const stopFile = info.outputPath('stop-backend')
    await mkdir(dirname(stopFile), { recursive: true })
    const server = spawn(python, ['-u', 'e2e/serve.py', stopFile], { stdio: ['ignore', 'pipe', 'inherit'] })
    const lines = createInterface({ input: server.stdout })
    const closed = once(server, 'close')
    try {
      const url = await Promise.race([
        once(lines, 'line', { signal: AbortSignal.timeout(20_000) }).then(([line]) => String(line)),
        closed.then(([code]) => { throw new Error('The disposable backend exited at startup: ' + code) }),
      ])
      expect(url).toMatch(/^http:\/\/127\.0\.0\.1:[0-9]+$/)
      expect((await request.get(url + '/openapi.json', { timeout: 5000 })).ok()).toBe(true)
      await use(url)
    } finally {
      lines.close()
      await writeFile(stopFile, '')
      const [code] = await Promise.race([closed, delay(12_000, [null], { ref: false })])
      if (code === null && server.exitCode === null && server.signalCode === null) server.kill()
      expect(code, 'Disposable backend shutdown').toBe(0)
    }
  },
})

export { expect } from '@playwright/test'
