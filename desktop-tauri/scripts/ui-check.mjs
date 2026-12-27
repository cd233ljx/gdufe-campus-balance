import { createServer } from 'vite'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync } from 'node:fs'

const venv = '../.venv-windows/Scripts/python.exe'
const server = await createServer({
  server: { host: '127.0.0.1', port: 0, strictPort: false, hmr: false, open: false },
  logLevel: 'error',
})
try {
  await server.listen()
  const port = server.httpServer.address().port
  const child = spawn(
    existsSync(venv) ? venv : 'python',
    ['-B', 'tests/ui_smoke.py', 'http://127.0.0.1:' + port + '/'],
    { windowsHide: true, stdio: 'inherit', env: { ...process.env, PYTHONUTF8: '1' } },
  )
  const [code] = await once(child, 'exit')
  process.exitCode = code ?? 1
} finally {
  await server.close()
}
