import { build } from 'vite'
import { readFile, writeFile, mkdir } from 'node:fs/promises'

// Keep the buyer preview independent of the dev server, environment files and network.
const result = await build({
  envDir: false,
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false,
    lib: { entry: 'src/main.tsx', name: 'LeadRelay', formats: ['iife'] },
    rolldownOptions: { output: { codeSplitting: false } },
    cssCodeSplit: false,
  },
})
const output = [result].flat().flatMap((r) => r.output)
const js = output.find((f) => f.type === 'chunk' && f.isEntry).code
const css = output.find((f) => f.fileName.endsWith('.css')).source
const icon = Buffer.from(await readFile('public/favicon.svg')).toString('base64')
const html = (await readFile('index.html', 'utf8'))
  .replace('/favicon.svg', 'data:image/svg+xml;base64,' + icon)
  .replace('</head>', () => '<style>' + css + '</style></head>')
  .replace(
    /<script type="module".*?<\/script>/,
    () => '<script>' + js.replaceAll('</script', '<\\/script') + '</script>',
  )
await mkdir('../output', { recursive: true })
await writeFile('../output/LeadRelay.html', html)
