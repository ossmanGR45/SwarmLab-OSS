import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { build } from 'vite'

// Library mode embeds the Village atlas. The viewer must work directly over file://.
const result = await build({
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false,
    lib: { entry: 'src/standaloneReplay.tsx', name: 'SwarmLabReplay', formats: ['iife'] },
  },
})
const { output } = Array.isArray(result) ? result[0] : result
const js = output.find(file => file.type === 'chunk')?.code
const css = output.find(file => file.fileName.endsWith('.css'))?.source
if (!js || !css || output.length !== 2) throw new Error('Expected one script and one stylesheet')
const licenses = await Promise.all(['react', 'react-dom', 'scheduler'].map(async name =>
  name + '\n' + await readFile('node_modules/' + name + '/LICENSE', 'utf8')))
const project = await Promise.all(['NOTICE', 'LICENSE'].map(name => readFile('../' + name, 'utf8')))
const html = `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SwarmLab · Decision Replay</title>
<style>${css}</style></head>
<body><main id="replay"></main>
<script>${js.replaceAll(/<\/script/gi, '<\\/script')}</script>
<!-- ${[...project, ...licenses].join('\n').replaceAll('\r\n', '\n')} -->
</body></html>`
await mkdir('../artifacts', { recursive: true })
await writeFile('../artifacts/SwarmLab-Decision-Replay.html', html)
