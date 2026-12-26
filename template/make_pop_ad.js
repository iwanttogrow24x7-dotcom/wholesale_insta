// Pop ad (design B), 1080 x 1080, with a background colour chosen per product.
// Usage: node make_pop_ad.js products/<CODE> <output-folder> [theme] [--strict]
// Writes <CODE> (main ad), then <CODE>-2, <CODE>-3... for each entry in "slides", as PNG and JPEG.
//   { "image": "red.png", "label": "Red" }  one per colour or print. Without a label the product
//   name is shown. Optional: "note", "theme", "image_box", and "rise": true for a close-up whose
//   cut-off bottom edge sits on the band.
// "theme" is a name from THEMES, an object with the same keys, or left out to match the photo.
// --strict stops with an error when a required detail is missing, instead of drawing a
// [PLACEHOLDER]. Use it for unattended runs. Needs Playwright.
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');

const args = process.argv.slice(2);
const strict = args.includes('--strict');
const [dir, out = '.', themeArg] = args.filter(a => a !== '--strict');
if (!dir) { console.error('Usage: node make_pop_ad.js products/<CODE> <output-folder>'); process.exit(1); }
const p = JSON.parse(fs.readFileSync(path.join(dir, 'product.json'), 'utf8'));
const code = path.basename(path.resolve(dir));

const fail = message => { console.error(`${code}: ${message}`); process.exit(1); };
const missing = ['name', 'price', 'unit', 'moq', 'delivery'].filter(k => !p[k]);
if (strict && missing.length) fail('missing ' + missing.join(', '));
if (!p.main_image) fail('missing main_image');
if ((p.slides || []).length > 9) fail('at most 9 slides, because Instagram allows 10 pictures in a post');

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// Missing details show as [PLACEHOLDER] so nothing is ever guessed.
const get = k => p[k] ? esc(p[k]) : `[${k.toUpperCase().replace('_', ' ')}]`;
const data = (f, type) => `data:${type};base64,${fs.readFileSync(f).toString('base64')}`;
const img = f => data(f, /\.jpe?g$/i.test(f) ? 'image/jpeg' : 'image/png');

// glow/mid/edge: background from centre to corners. strip: bottom band. ink: text and icons.
const THEMES = {
  yellow: { glow: '#fff0a0', mid: '#ffdc3f', edge: '#ffcb1a', strip: '#6b46cc', ink: '#3a1f86', sticker: '#e8385a', stickerText: '#fff' },
  lilac: { glow: '#ffffff', mid: '#dccdff', edge: '#bfa6fa', strip: '#5a37b8', ink: '#33197d', sticker: '#ffd52e', stickerText: '#33197d' },
  blue: { glow: '#e9f7ff', mid: '#a9dcfb', edge: '#7cc4f2', strip: '#1f5fae', ink: '#123c78', sticker: '#ffd52e', stickerText: '#123c78' },
  peach: { glow: '#fff3ea', mid: '#ffd3b8', edge: '#ffbb96', strip: '#a93a2c', ink: '#6d1f18', sticker: '#d92b50', stickerText: '#fff' },
  mint: { glow: '#effcf4', mid: '#b9ebcd', edge: '#92dab0', strip: '#17694a', ink: '#0e4732', sticker: '#ffd52e', stickerText: '#0e4732' },
};
// Finds the photo's main colour and returns the theme closest to it.
const matchPhoto = async (page, file) => {
  await page.setContent(`<img src="${img(file)}">`);
  const hue = await page.evaluate(async () => {
    const i = document.images[0];
    await i.decode();
    const k = document.createElement('canvas'), g = k.getContext('2d');
    k.width = k.height = 100;
    g.drawImage(i, 0, 0, 100, 100);
    const d = g.getImageData(0, 0, 100, 100).data, bins = Array(36).fill(0);
    let solid = 0;
    for (let n = 0; n < d.length; n += 4) {
      if (d[n + 3] < 200) continue;
      solid++;
      const [r, gr, b] = [d[n], d[n + 1], d[n + 2]], max = Math.max(r, gr, b), span = max - Math.min(r, gr, b);
      if (max < 50 || span / max < 0.25) continue;
      const h = max === r ? ((gr - b) / span + 6) % 6 : max === gr ? (b - r) / span + 2 : (r - gr) / span + 4;
      bins[Math.floor(h * 6) % 36] += span / 255;
    }
    if (!solid) throw new Error('the picture is empty');
    const near = bins.map((v, n) => v + bins[(n + 1) % 36] + bins[(n + 35) % 36]);
    const top = near.indexOf(Math.max(...near));
    return near[top] / solid < 0.02 ? null : top * 10 + 5;
  });
  if (hue === null) return THEMES.blue; // black, white and grey products
  return hue < 40 || hue >= 320 ? THEMES.peach : hue < 70 ? THEMES.yellow : hue < 170 ? THEMES.mint : hue < 235 ? THEMES.blue : THEMES.lilac;
};
const pickTheme = async (page, choice, file) => {
  if (!choice || choice === 'auto') return matchPhoto(page, path.join(dir, file));
  const theme = typeof choice === 'object' ? choice : THEMES[choice];
  if (!theme) fail(`"theme" must be one of: ${Object.keys(THEMES).join(', ')}`);
  return theme;
};

const fonts = [600, 700, 800].flatMap(w => [['latin', 'U+0000-00FF,U+2000-206F'], ['latin-ext', 'U+0100-02FF,U+20A0-20C0']].map(([s, r]) =>
  `@font-face{font-family:Baloo;font-weight:${w};unicode-range:${r};src:url(${data(path.join(__dirname, 'fonts', `baloo-2-${s}-${w}-normal.woff2`), 'font/woff2')})}`)).join('');
const svg = (size, body) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">${body}</svg>`;
const BOX = svg(62, '<path d="M12 2.5 21 7v10l-9 4.5L3 17V7z"/><path d="M3 7l9 4.5L21 7M12 11.5v10M7.5 4.75l9 4.5"/>');
const TRUCK = svg(66, '<path d="M5 17H2V5h12v12H9M14 9h4.5L22 13v4h-2M14 17h2"/><circle cx="7" cy="17.5" r="2"/><circle cx="18" cy="17.5" r="2"/>');

const shadowIn = c => ([x, y, w, h, blur, o]) => `<div class="abs shadow" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px;border-radius:50%;background:${c.ink};filter:blur(${blur}px);opacity:${o}"></div>`;
// Placeholder sizes: placeAuto() fits them to the product.
const AUTO_SHADOWS = [[340, 912, 400, 60, 20, 0.55], [390, 934, 300, 26, 7, 0.75]];
const b = p.pop_image_box;
// Without a box, placeAuto() sizes the product to its proportions, clear of the badges.
const main = b ? `left:${b.x}px;top:${b.y}px;width:${b.width}px` : null;
const shadows = (p.pop_shadows || AUTO_SHADOWS)
const features = [p.size, p.highlight].filter(Boolean).map(esc).join(', ');

const head = c => `<!doctype html><meta charset="utf-8"><style>${fonts}
*{box-sizing:border-box;margin:0;padding:0}
body{width:1080px;height:1080px;overflow:hidden;position:relative;font-family:Baloo;color:${c.ink};background:radial-gradient(circle 640px at 540px 560px,${c.glow} 0,${c.mid} 60%,${c.edge} 100%)}
svg{display:block;flex:none;margin:0 auto 6px;color:${c.strip}}.abs{position:absolute}
h1{font-weight:800;font-size:77px;line-height:.95;letter-spacing:-1px;text-align:center;text-wrap:balance}
.badge{background:#fff;border-radius:30px;padding:18px 12px 14px;text-align:center;line-height:1.05;box-shadow:0 8px 20px ${c.ink}30}
.sticker{left:756px;top:212px;width:290px;height:290px;border-radius:50%;background:${c.sticker};color:${c.stickerText};display:flex;flex-direction:column;align-items:center;justify-content:center;transform:rotate(6deg);box-shadow:0 10px 24px ${c.ink}40;font-weight:700;line-height:1}
</style><body>
<div class="abs" style="left:0;right:0;top:858px;bottom:0;background:${c.strip}"></div>`;
const footer = (c, middle, size) => `<div class="abs" style="left:44px;right:56px;top:972px;height:84px;display:flex;justify-content:space-between;align-items:center;color:#fff;font-weight:700;font-size:${size}px;white-space:nowrap"><span style="background:#fff;color:${c.ink};border-radius:24px;height:84px;display:flex;align-items:center;gap:12px;padding:0 24px 0 14px;font-weight:800;font-size:36px"><img src="${img(path.join(__dirname, 'logo.png'))}" style="width:68px;height:68px">VOID STAR</span><span>${middle}</span><span>DM @shop.voidstar</span></div>`;

const mainAd = c => head(c) + `
<div class="abs" style="left:60px;right:60px;top:34px"><h1>${get('name')}</h1></div>
${shadows.map(shadowIn(c)).join('')}<img class="abs" src="${img(path.join(dir, p.main_image))}" ${main ? `style="${main}"` : 'data-auto="main"'}>
<div class="abs sticker"><div style="font-size:27px">Wholesale price</div><div id="price" style="font-size:112px;font-weight:800;line-height:.95;letter-spacing:-3px;white-space:nowrap">₹${get('price')}</div><div style="font-size:33px">${get('unit')}</div></div>
<div class="abs badge" style="left:44px;top:262px;width:216px">${BOX}<div style="font-size:28px;font-weight:700">MOQ</div><div style="font-size:42px;font-weight:800">${get('moq')}</div></div>
<div class="abs badge" style="left:838px;top:556px;width:204px">${TRUCK}<div style="font-size:35px;font-weight:800;line-height:.95">${get('delivery')}</div>${p.delivery_note ? `<div style="font-size:24px;font-weight:600;margin-top:8px">${esc(p.delivery_note)}</div>` : ''}</div>
${footer(c, features, 32)}`;

const slide = (c, v) => {
  const title = v.label || v.title;
  const box = v.image_box;
  const place = box ? `left:${box.x}px;top:${box.y}px;width:${box.width}px`
    : v.rise ? 'left:140px;top:170px;width:800px;height:689px;object-fit:contain;object-position:50% 100%'
    : null;
  const under = v.rise ? '' : AUTO_SHADOWS.map(shadowIn(c)).join('');
  return head(c) + `
<div class="abs" style="left:60px;right:60px;top:34px"><h1 style="font-size:${title ? 104 : 77}px">${title ? esc(title) : get('name')}</h1></div>
${under}<img class="abs" src="${img(path.join(dir, v.image))}" ${place ? `style="${place}"` : 'data-auto="slide"'}>
${v.note ? `<div class="abs badge" style="left:44px;top:262px;width:250px;padding:22px 18px;font-size:36px;font-weight:800;line-height:1">${esc(v.note)}</div>` : ''}
${footer(c, `₹${get('price')} ${get('unit')}, MOQ ${get('moq')}`, 28)}`;
};

// Runs in the page.
const placeAuto = () => {
  const i = document.querySelector('[data-auto]');
  if (!i) return;
  const shape = i.naturalWidth / i.naturalHeight;
  // Free areas as [left, right, top, bottom]: tall products stand between the badges,
  // wide ones use the space below the MOQ badge and left of the delivery badge.
  const [l, r, t, b] = i.dataset.auto === 'slide' ? [90, 990, 180, 950] : shape > 1.15 ? [44, 822, 450, 950] : [270, 820, 205, 950];
  const w = Math.min(r - l, (b - t) * shape), h = w / shape;
  const x = (l + r - w) / 2, y = b - h - (b - t - h) * 0.3 * (shape > 1.15);
  Object.assign(i.style, { left: x + 'px', top: y + 'px', width: w + 'px' });
  document.querySelectorAll('.shadow').forEach((s, n) => {
    const sw = w * (n ? 0.8 : 0.98);
    Object.assign(s.style, { left: x + (w - sw) / 2 + 'px', width: sw + 'px', top: y + h - (n ? 16 : 38) + 'px' });
  });
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1080 } });
  fs.mkdirSync(out, { recursive: true });
  const mainTheme = await pickTheme(page, themeArg || p.theme, p.main_image);
  const pages = [mainAd(mainTheme)];
  for (const v of p.slides || []) {
    if (!v.image) fail('a slide has no image');
    // Colour slides match their own photo; close-ups keep the main ad's colour.
    pages.push(slide(v.theme || !v.rise ? await pickTheme(page, v.theme, v.image) : mainTheme, v));
  }
  for (const [i, html] of pages.entries()) {
    await page.setContent(html);
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].map(i => i.decode()));
      // Shrink long names and prices so they stay inside their space.
      const h = document.querySelector('h1'), pr = document.getElementById('price');
      for (let s = parseFloat(getComputedStyle(h).fontSize); s > 36 && (h.offsetHeight > 150 || h.scrollWidth > 960); s--) h.style.fontSize = s - 1 + 'px';
      if (pr) for (let s = 112; s > 50 && pr.offsetWidth > 250; s -= 2) pr.style.fontSize = s - 2 + 'px';
    });
    await page.evaluate(placeAuto);
    const file = path.join(out, i ? `${code}-${i + 1}` : code);
    await page.screenshot({ path: file + '.png' });
    await page.screenshot({ path: file + '.jpg', type: 'jpeg', quality: 95 });
    console.log('Saved', file + '.png', 'and .jpg');
  }
  await browser.close();
})().catch(error => fail(error.message));
