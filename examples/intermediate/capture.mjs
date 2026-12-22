// Render frames in headless Chrome: node capture.mjs [--frames 90] [--every 2] [--width 640]
//                                   [--height 360] [--out out] [--channel chrome]
// Serves the repository root on 127.0.0.1 so the page can import ../../scripts/*.mjs.
import { createServer } from 'node:http';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { extname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';
import { chromium } from 'playwright-core';

const { values } = parseArgs({
  options: {
    frames: { type: 'string', default: '90' }, every: { type: 'string', default: '2' },
    width: { type: 'string', default: '640' }, height: { type: 'string', default: '360' },
    out: { type: 'string', default: 'out' }, channel: { type: 'string', default: 'chrome' },
  },
});
if (!(Number(values.every) >= 1 && Number(values.frames) >= Number(values.every))) {
  console.error('capture: --every must be at least 1 and --frames at least as large as --every');
  process.exit(2);
}
const here = fileURLToPath(new URL('.', import.meta.url));
const root = resolve(here, '../..');
const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript' };

const server = createServer(async (request, response) => {
  const path = resolve(join(root, decodeURIComponent(new URL(request.url, 'http://x').pathname)));
  if (!path.startsWith(root + sep)) { response.writeHead(403).end(); return; }
  try {
    const body = await readFile(path);
    response.writeHead(200, { 'content-type': types[extname(path)] || 'application/octet-stream' }).end(body);
  } catch {
    response.writeHead(404).end();
  }
});
await new Promise((done) => server.listen(0, '127.0.0.1', done));

const browser = await chromium.launch({
  channel: values.channel, headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'], // software GL: same pixels without a GPU
});
let failed = false;
try {
  const width = Number(values.width), height = Number(values.height);
  const page = await browser.newPage({ viewport: { width, height } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !m.text().includes('favicon') && !m.text().includes('404')) errors.push(m.text()); });
  await page.goto(`http://127.0.0.1:${server.address().port}/examples/intermediate/index.html?w=${width}&h=${height}`);
  await page.waitForFunction('window.ready === true', null, { timeout: 30000 });
  const out = resolve(here, values.out);
  await mkdir(out, { recursive: true });
  const canvas = page.locator('canvas');
  const hashes = new Map();
  let info;
  let written = 0;
  for (let frame = Number(values.every); frame <= Number(values.frames); frame += Number(values.every)) {
    info = await page.evaluate((f) => window.seek(f), frame);
    const png = await canvas.screenshot();
    hashes.set(frame, createHash('sha256').update(png).digest('hex'));
    await writeFile(join(out, `frame.${String(frame).padStart(4, '0')}.png`), png);
    written++;
  }
  // Seek backwards to the middle frame and compare: proves the render does not depend on history.
  const check = [...hashes.keys()][Math.floor(hashes.size / 2)];
  await page.evaluate((f) => window.seek(f), check);
  const again = createHash('sha256').update(await canvas.screenshot()).digest('hex');
  const repeatable = again === hashes.get(check);
  if (errors.length || !repeatable) failed = true;
  console.log(JSON.stringify({ written, checkedFrame: check, repeatable, ...info, errors }));
} finally {
  await browser.close();
  server.close();
}
process.exitCode = failed ? 1 : 0;
