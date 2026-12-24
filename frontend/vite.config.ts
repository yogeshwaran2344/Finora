import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import { request } from 'node:http'
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { resolve } from 'node:path'

function localEmailSetup(): Plugin {
  return {
    name: 'local-email-setup',
    configureServer(server) {
      const python = resolve(server.config.root, '../.local-run/venv/Scripts/python.exe')
      const script = resolve(server.config.root, '../backend/scripts/local_email_setup.py')
      if (!existsSync(python) || !existsSync(script)) return
      const child = spawn(python, [script], { windowsHide: true, stdio: 'ignore' })
      child.on('error', () => {})
      server.httpServer?.once('close', () => child.kill())

      // Expose the setup form only to the local development browser. Never proxy
      // arbitrary paths, remote hosts, or requests from another origin.
      server.middlewares.use((req, res, next) => {
        const path = req.url?.split('?')[0]
        if (!path?.startsWith('/__local_email_setup')) return next()
        const host = req.headers.host || ''
        const port = req.socket.localPort
        const remote = req.socket.remoteAddress || ''
        const local = ['127.0.0.1', '::1', '::ffff:127.0.0.1'].includes(remote)
        const validHost = host === `localhost:${port}` || host === `127.0.0.1:${port}`
        const get = req.method === 'GET' && path === '/__local_email_setup/'
        const post = req.method === 'POST' && path === '/__local_email_setup/configure'
        if (!local || !validHost || (!get && !post) ||
            (post && req.headers.origin !== `http://${host}`)) {
          res.writeHead(403).end('Forbidden')
          return
        }
        const upstream = request({
          hostname: '127.0.0.1', port: 8765, path: get ? '/' : '/configure',
          method: req.method,
          headers: {
            host: '127.0.0.1:8765',
            ...(post ? {
              origin: 'http://127.0.0.1:8765',
              'content-type': req.headers['content-type'] || '',
              'content-length': req.headers['content-length'] || '0',
              'x-setup-token': req.headers['x-setup-token'] || '',
            } : {}),
          },
        }, response => {
          res.writeHead(response.statusCode || 502, response.headers)
          response.pipe(res)
        })
        upstream.on('error', () => {
          if (!res.headersSent) res.writeHead(503, { 'content-type': 'text/plain; charset=utf-8' })
          res.end('Local email setup is unavailable. Restart the FINORA development server.')
        })
        req.pipe(upstream)
      })
    },
  }
}

export default defineConfig({ plugins: [react(), localEmailSetup()], server: { port: 5173 } })
