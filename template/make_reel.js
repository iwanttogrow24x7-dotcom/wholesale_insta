// Vertical poster and video, 1080 x 1920, in the same style as make_pop_ad.js. Run that one first.
// Usage: node make_reel.js products/<CODE> <output-folder> poster|video [music.mp3]
// Reads product.json and <CODE>-themes.json. Writes <CODE>-poster.jpg or <CODE>-video.mp4.
//   "hook": short line above the name. "call_to_action", "handle": last screen.
//   "backdrop": optional picture that replaces the plain background behind the main product.
// The video is drawn frame by frame, so it is the same on a slow and a fast computer. Needs Playwright and ffmpeg.
const fs = require('fs'), path = require('path');
const { spawn } = require('child_process');
const { once } = require('events');
const { chromium } = require('playwright');

const [dir, out, kind, music] = process.argv.slice(2);
if (!['poster', 'video'].includes(kind)) { console.error('Usage: node make_reel.js products/<CODE> <output-folder> poster|video [music.mp3]'); process.exit(1); }
const code = path.basename(path.resolve(dir));
const p = JSON.parse(fs.readFileSync(path.join(dir, 'product.json'), 'utf8'));
const themes = JSON.parse(fs.readFileSync(path.join(out, `${code}-themes.json`), 'utf8'));
const FPS = 30, MAX_SLIDES = 5;

const esc = s => String(s || '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const data = (f, type) => `data:${type};base64,${fs.readFileSync(f).toString('base64')}`;
const img = f => data(f, /\.jpe?g$/i.test(f) ? 'image/jpeg' : 'image/png');
const photo = f => img(path.join(dir, f));
const logo = img(path.join(__dirname, 'logo.png'));
const fonts = [600, 700, 800].flatMap(w => [['latin', 'U+0000-00FF,U+2000-206F'], ['latin-ext', 'U+0100-02FF,U+20A0-20C0']].map(([s, r]) =>
  `@font-face{font-family:Baloo;font-weight:${w};unicode-range:${r};src:url(${data(path.join(__dirname, 'fonts', `baloo-2-${s}-${w}-normal.woff2`), 'font/woff2')})}`)).join('');

// Apps cover the top 220 and the bottom 340 pixels with their own buttons, so no text goes there.
const STRIP = 1390;
const title = (text, small = '') => `<div class="abs title" data-in="down" data-at="0.15">${small ? `<div class="hook">${esc(small)}</div>` : ''}<h1>${esc(text)}</h1></div>`;
// box: free area as left, top, width, height. The product stands on its lower edge.
const product = (file, box, c, from) => `<div class="abs product" data-in="${from}" data-at="0.05" style="left:${box[0]}px;top:${box[1]}px;width:${box[2]}px;height:${box[3]}px">
  <div class="shadow" style="background:${c.ink}"></div><img class="sway" src="${photo(file)}"></div>`;
const brand = c => `<div class="abs brand" style="color:${c.ink}"><img src="${logo}">VOID STAR</div>`;
const scene = (seconds, c, body, backdrop) => ({ seconds, html: `<section style="color:${c.ink};background:radial-gradient(circle 1050px at 540px 940px,${c.glow} 0,${c.mid} 60%,${c.edge} 100%)">
  ${backdrop ? `<img class="abs backdrop" src="${photo(backdrop)}"><div class="abs veil" style="background:linear-gradient(${c.glow} 14%,${c.glow}00 42%)"></div>` : ''}
  <div class="abs" style="left:0;right:0;top:${STRIP}px;bottom:0;background:${c.strip}"></div>${body}</section>` });

const FULL = [110, 640, 860, 800], main = themes[0];
const facts = [p.size, p.highlight].filter(Boolean).join(', ');
const opening = scene(2.6, main, title(p.name, p.hook) + product(p.main_image, FULL, main, 'up') + brand(main), p.backdrop);
const badge = (top, at, small, big, note) => `<div class="abs badge" data-in="right" data-at="${at}" style="top:${top}px"><div style="font-size:34px;font-weight:700">${esc(small)}</div><div class="fit" style="font-size:54px;font-weight:800">${esc(big)}</div>${note ? `<div style="font-size:30px;font-weight:600;margin-top:6px">${esc(note)}</div>` : ''}</div>`;

const scenes = kind === 'poster' ? [scene(1, main, title(p.name, facts) + product(p.main_image, FULL, main, 'up') + brand(main), p.backdrop)] : [
  opening,
  ...(p.slides || []).map((s, i) => [s, themes[i + 1], i]).slice(0, MAX_SLIDES).map(([s, c, i]) =>
    scene(1.9, c, title(s.label || s.title || p.name) + product(s.image, FULL, c, i % 2 ? 'left' : 'right') + brand(c))),
  scene(3.6, main, title(p.name, facts) + product(p.main_image, [50, 640, 590, 800], main, 'left')
    + `<div class="abs sticker" data-in="spin" data-at="0.45" style="background:${main.sticker};color:${main.stickerText}"><div style="font-size:36px">Wholesale price</div><div class="fit" style="font-size:142px;font-weight:800;letter-spacing:-4px;line-height:.95">₹${esc(p.price)}</div><div style="font-size:42px">${esc(p.unit)}</div></div>`
    + badge(1010, 0.8, 'MOQ', p.moq) + badge(1185, 1.1, '', p.delivery, p.delivery_note) + brand(main)),
  scene(2.4, main, `<div class="abs card" data-in="pop" data-at="0.1"><img src="${logo}"><div style="font-size:112px;font-weight:800;line-height:1">VOID STAR</div></div>
    <div class="abs cta" data-in="up" data-at="0.45" style="background:${main.sticker};color:${main.stickerText}"><div style="font-size:62px;font-weight:800">${esc(p.call_to_action)}</div><div style="font-size:52px;font-weight:700">${esc(p.handle)}</div></div>`),
];
// A short video is slowed down when the voice needs more time.
const slower = kind === 'video' ? Math.max(1, (p.min_seconds || 0) / scenes.reduce((sum, s) => sum + s.seconds, 0)) : 1;
let at = 0;
for (const s of scenes) s.seconds *= slower;
for (const s of scenes) { s.start = at; at += s.seconds; }

const html = `<!doctype html><meta charset="utf-8"><style>${fonts}
*{box-sizing:border-box;margin:0;padding:0}body{width:1080px;height:1920px;overflow:hidden;font-family:Baloo;position:relative}
section{position:absolute;inset:0;overflow:hidden}.abs{position:absolute}.backdrop{width:1080px;height:${STRIP}px;object-fit:cover}.veil{inset:0;height:${STRIP}px}
.title{left:70px;right:70px;top:250px;height:350px;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.hook{font-size:46px;font-weight:700;line-height:1.1;margin-bottom:14px}h1{font-weight:800;font-size:112px;line-height:.95;letter-spacing:-1px;text-wrap:balance}
.product img{position:absolute;left:0;bottom:0;width:100%;height:100%;object-fit:contain;object-position:50% 100%;transform-origin:50% 100%}
.shadow{position:absolute;left:12%;right:12%;bottom:-22px;height:58px;border-radius:50%;filter:blur(20px);opacity:.6}
.brand{left:50%;top:1486px;transform:translateX(-50%);background:#fff;border-radius:34px;padding:10px 36px 10px 20px;display:flex;align-items:center;gap:16px;font-weight:800;font-size:50px;white-space:nowrap}.brand img{width:84px;height:84px}
.sticker{left:634px;top:590px;width:396px;height:396px;border-radius:50%;display:flex;flex-direction:column;align-items:center;justify-content:center;font-weight:700;line-height:1;box-shadow:0 14px 34px #0004}
.badge{left:662px;width:350px;background:#fff;border-radius:34px;padding:20px 16px 14px;text-align:center;line-height:1.02;box-shadow:0 10px 26px #0003}
.card{left:140px;right:140px;top:470px;background:#fff;border-radius:60px;padding:60px 20px 50px;text-align:center;box-shadow:0 16px 40px #0003}.card img{width:420px;height:420px;display:block;margin:0 auto 20px}
.cta{left:110px;right:110px;top:1190px;border-radius:50px;padding:34px 20px 24px;text-align:center;line-height:1.1;box-shadow:0 12px 30px #0003}
</style><body>${scenes.map(s => s.html).join('')}`;

// Runs in the page. Every position depends only on the time t.
const setup = async times => {
  await document.fonts.ready;
  await Promise.all([...document.images].map(i => i.decode()));
  for (const h of document.querySelectorAll('h1'))
    for (let s = 112; s > 44 && (h.offsetHeight > (h.previousElementSibling ? 230 : 320) || h.scrollWidth > 940); s -= 2) h.style.fontSize = s - 2 + 'px';
  for (const f of document.querySelectorAll('.fit')) {
    const room = f.parentElement.clientWidth - 44;
    f.style.width = 'max-content'; f.style.maxWidth = f.closest('.badge') ? room + 'px' : 'none'; f.style.margin = '0 auto';
    for (let s = parseFloat(getComputedStyle(f).fontSize); s > 30 && (f.offsetWidth > room || f.offsetHeight > 150); s -= 2) f.style.fontSize = s - 2 + 'px';
  }
  const sections = [...document.querySelectorAll('section')];
  const back = x => 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2;  // overshoots a little, then settles
  const step = x => Math.min(1, Math.max(0, x));
  const moves = { down: x => `translateY(${(1 - x) * -500}px)`, up: x => `translateY(${(1 - x) * 900}px)`, left: x => `translateX(${(1 - x) * -1000}px)`,
    right: x => `translateX(${(1 - x) * 1000}px)`, pop: x => `scale(${x})`, spin: x => `rotate(${6 - (1 - x) * 200}deg) scale(${x})` };
  window.draw = t => sections.forEach((s, i) => {
    const local = t - times[i].start, last = i === sections.length - 1;
    s.style.display = local >= 0 && (last || local < times[i].seconds + 0.5) ? '' : 'none';
    if (s.style.display) return;
    s.style.clipPath = i && local < 0.45 ? `circle(${step(local / 0.45) ** 2 * 1300}px at 540px 1000px)` : '';
    // The first frame is what people see before the video plays, so it is already complete.
    for (const e of s.querySelectorAll('[data-in]')) e.style.transform = moves[e.dataset.in](i ? back(step((local - e.dataset.at) / 0.55)) : 1);
    for (const e of s.querySelectorAll('.sway')) e.style.transform = `rotate(${Math.sin(local * 2.4) * 1.3}deg) scale(${0.95 + 0.05 * step(local / 3)})`;
  });
  window.draw(0);
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
  await page.setContent(html);
  await page.evaluate(setup, scenes.map(({ start, seconds }) => ({ start, seconds })));
  const file = path.join(out, `${code}-${kind}.${kind === 'poster' ? 'jpg' : 'mp4'}`);
  if (kind === 'poster') {
    await page.evaluate(() => window.draw(3));
    await page.screenshot({ path: file, type: 'jpeg', quality: 92 });
  } else {
    // Instagram and Facebook want H.264, AAC at 48 kHz, no edit lists and the index at the start of the file.
    const sound = music ? ['-stream_loop', '-1', '-i', music] : ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo'];
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', FPS, '-i', '-', ...sound,
      '-map', '0:v', '-map', '1:a', '-t', at.toFixed(2), '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '21',
      '-maxrate', '8M', '-bufsize', '16M', '-bf', '0', '-g', FPS * 2, '-flags', '+cgop', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
      ...(music ? ['-af', `afade=t=out:st=${(at - 1).toFixed(2)}:d=1`] : []),
      '-c:a', 'aac', '-ar', '48000', '-ac', '2', '-b:a', '128k', '-use_editlist', '0', '-movflags', '+faststart', file], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = once(ff, 'close');
    ff.stdin.on('error', () => {});  // ffmpeg's own message says what went wrong
    for (let n = 0; n < Math.round(at * FPS); n++) {
      await page.evaluate(t => window.draw(t), n / FPS);
      if (!ff.stdin.write(await page.screenshot({ type: 'jpeg', quality: 93 }))) await Promise.race([once(ff.stdin, 'drain'), done]);
      if (ff.exitCode !== null) break;
    }
    ff.stdin.end();
    const [exit] = await done;
    if (exit) throw new Error('ffmpeg could not make the video');
  }
  console.log('Saved', file);
  await browser.close();
})().catch(error => { console.error(`${code}: ${error.message}`); process.exit(1); });
