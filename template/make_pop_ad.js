// Pop ad (design B), 1080 x 1080, with a background colour chosen per product.
// Usage: node make_pop_ad.js products/<CODE> <output-folder> [theme] [--strict]
// Writes <CODE> (main ad), then <CODE>-2, <CODE>-3... for each entry in "slides", as PNG and JPEG.
//   { "image": "red.png", "label": "Red" }  one per design, colour or print. It gets the same
//   price, MOQ and delivery as the main ad. Without a label the product name is shown.
//   { "image": "open.png", "label": "What's inside", "detail": true }  an inside or detail view. It never
//   shows price or MOQ. Optional: "note", "image_box", and "rise": true for a close-up whose
//   cut-off bottom edge sits on the band.
// "theme" is a name from THEMES, any colour as "#rrggbb" (it is turned into a light shade), an object with the same keys, or left out to choose one that
// suits the photos. All pictures of a product share it, except the main picture when "main_theme"
// is given and any slide that has its own "theme".
// The backgrounds that were used are saved as <CODE>-themes.json, so that make_reel.js can match them.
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
  peach: { glow: '#fff3ea', mid: '#ffd3b8', edge: '#ffbb96', strip: '#8c2f63', ink: '#5a1a40', sticker: '#d92b50', stickerText: '#fff' },
  pink: { glow: '#ffa9cb', mid: '#ff8dba', edge: '#f974a8', strip: '#a3195b', ink: '#6b0f3c', sticker: '#ffd52e', stickerText: '#6b0f3c' },
  mint: { glow: '#effcf4', mid: '#b9ebcd', edge: '#92dab0', strip: '#17694a', ink: '#0e4732', sticker: '#ffd52e', stickerText: '#0e4732' },
};
// Chooses one background for the whole post: the product has to stand out from it in every
// photo, and of the backgrounds where it does, the one whose colour is also in the product wins.
const matchPhotos = async (page, files) => {
  await page.setContent(files.map(f => `<img src="${img(path.join(dir, f))}">`).join(''));
  const best = await page.evaluate(async themes => {
    const lab = c => {
      const [r, g, b] = c.map(v => (v /= 255) > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92);
      const [x, y, z] = [(0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505, 0.2126 * r + 0.7152 * g + 0.0722 * b, (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089]
        .map(v => v > 0.008856 ? Math.cbrt(v) : 7.787 * v + 16 / 116);
      return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
    };
    const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
    const score = themes.map(([name, hex]) => ({ name, lab: lab([1, 3, 5].map(n => parseInt(hex.slice(n, n + 2), 16))), contrast: Infinity, shared: 0 }));
    for (const i of document.images) {
      await i.decode();
      const k = document.createElement('canvas'), g = k.getContext('2d');
      k.width = k.height = 100;
      g.drawImage(i, 0, 0, 100, 100);
      const d = g.getImageData(0, 0, 100, 100).data, px = [];
      for (let n = 0; n < d.length; n += 4) if (d[n + 3] > 200) px.push(lab([d[n], d[n + 1], d[n + 2]]));
      if (!px.length) throw new Error('the picture is empty');
      // The most common colour is the product's own colour.
      const bins = {};
      for (const c of px) (bins[c.map(v => Math.round(v / 12))] ||= []).push(c);
      const top = Object.values(bins).sort((a, b) => b.length - a.length)[0];
      const own = [0, 1, 2].map(n => top.reduce((sum, c) => sum + c[n], 0) / top.length);
      for (const s of score) {
        s.contrast = Math.min(s.contrast, far(own, s.lab));
        // Compares hue only, so that a pale background matches a strong print.
        const hue = Math.atan2(s.lab[2], s.lab[1]);
        s.shared += px.filter(c => Math.hypot(c[1], c[2]) > 15 && Math.cos(Math.atan2(c[2], c[1]) - hue) > 0.94).length / px.length;
      }
    }
    const clear = score.filter(s => s.contrast >= 40);
    return (clear.length ? clear.sort((a, b) => b.shared - a.shared) : score.sort((a, b) => b.contrast - a.contrast))[0].name;
  }, Object.entries(THEMES).map(([name, t]) => [name, t.mid]));
  console.log(`${code}: background ${best}`);
  return THEMES[best];
};
// Builds a background from any colour: a light shade of it, with a dark strip and text of the same hue.
const fromColour = hex => {
  const [r, g, b] = [1, 3, 5].map(n => parseInt(hex.slice(n, n + 2), 16) / 255).map(v => v > 0.04045 ? ((v + 0.055) / 1.055) ** 2.4 : v / 12.92);
  // OKLCH keeps the same lightness readable for every hue.
  const l = Math.cbrt(0.41222 * r + 0.53633 * g + 0.05145 * b), m = Math.cbrt(0.21190 * r + 0.68070 * g + 0.10740 * b), s = Math.cbrt(0.08830 * r + 0.28172 * g + 0.62998 * b);
  const A = 1.978 * l - 2.4286 * m + 0.4506 * s, B = 0.0259 * l + 0.7828 * m - 0.8087 * s;
  const own = 0.2105 * l + 0.7936 * m - 0.0041 * s, grey = Math.hypot(A, B) < 0.008;
  const strength = grey ? 0 : Math.min(1, Math.hypot(A, B) / 0.12), degrees = (Math.atan2(B, A) * 180 / Math.PI + 360) % 360;
  const shade = (L, chroma, hue = Math.atan2(B, A)) => {
    for (let C = chroma * strength; ; C -= 0.004) {
      const a = Math.max(C, 0) * Math.cos(hue), b = Math.max(C, 0) * Math.sin(hue);
      const [x, y, z] = [L + 0.3963 * a + 0.2158 * b, L - 0.1056 * a - 0.0639 * b, L - 0.0895 * a - 1.2915 * b].map(v => v ** 3);
      const rgb = [4.0767 * x - 3.3077 * y + 0.2310 * z, -1.2685 * x + 2.6098 * y - 0.3413 * z, -0.0042 * x - 0.7034 * y + 1.7076 * z];
      if (C > 0 && rgb.some(v => v < 0 || v > 1)) continue;
      return '#' + rgb.map(v => Math.min(1, Math.max(0, v))).map(v => Math.round(255 * (v > 0.0031308 ? 1.055 * v ** (1 / 2.4) - 0.055 : 12.92 * v)).toString(16).padStart(2, '0')).join('');
    }
  };
  // Yellows are only clean when they are bright, and their dark shades are brown.
  const edge = Math.min(0.93, Math.max(0.82, own)), warm = strength > 0.3 && degrees > 40 && degrees < 115;
  const dark = warm ? 0.85 : undefined, ink = shade(0.3, 0.1, dark);
  return { glow: shade(0.98, 0.03), mid: shade(edge + (0.98 - edge) * 0.4, 0.08), edge: shade(edge, 0.125), strip: shade(0.42, 0.13, dark), ink, sticker: warm ? '#d92b50' : '#ffd52e', stickerText: warm ? '#fff' : ink };
};
const pickTheme = async (page, choice, files) => {
  if (!choice || choice === 'auto') return matchPhotos(page, files);
  const theme = typeof choice === 'object' ? choice : /^#[0-9a-f]{6}$/i.test(choice) ? fromColour(choice) : THEMES[choice];
  if (!theme) fail(`"theme" must be a colour as #rrggbb or one of: ${Object.keys(THEMES).join(', ')}`);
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
// The strip has room for about 24 letters between the logo and the handle. Longer texts ran into both.
const features = esc([[p.size, p.highlight].filter(Boolean).join(', '), p.size || '', p.highlight || ''].find(t => t && t.length <= 24) || '');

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

const ad = (c, title, image, own) => head(c) + `
<div class="abs" style="left:60px;right:60px;top:34px"><h1>${title ? esc(title) : get('name')}</h1></div>
${(own ? shadows : AUTO_SHADOWS).map(shadowIn(c)).join('')}<img class="abs" src="${img(path.join(dir, image))}" ${own && main ? `style="${main}"` : 'data-auto="main"'}>
<div class="abs sticker"><div style="font-size:27px">Wholesale price</div><div id="price" style="font-size:112px;font-weight:800;line-height:.95;letter-spacing:-3px;white-space:nowrap">₹${get('price')}</div><div style="font-size:33px">${get('unit')}</div></div>
<div class="abs badge" style="left:44px;top:262px;width:216px">${BOX}<div style="font-size:28px;font-weight:700">MOQ</div><div style="font-size:42px;font-weight:800">${get('moq')}</div></div>
<div class="abs badge" style="left:838px;top:556px;width:204px">${TRUCK}<div style="font-size:35px;font-weight:800;line-height:.95">${get('delivery')}</div>${p.delivery_note ? `<div style="font-size:24px;font-weight:600;margin-top:8px">${esc(p.delivery_note)}</div>` : ''}</div>
${footer(c, features, 32)}`;

const isDetail = v => v.detail || v.rise;
const detail = (c, v) => {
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
${footer(c, '', 32)}`;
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
  const slides = p.slides || [], own = choice => choice ? pickTheme(page, choice, []) : null;
  let mainTheme = await own(p.main_theme);
  // The shared background only has to suit the pictures that use it.
  const sharing = [...(mainTheme ? [] : [p.main_image]), ...slides.filter(v => !v.theme && !isDetail(v)).map(v => v.image)];
  const shared = !sharing.length && !themeArg && !p.theme ? mainTheme : await pickTheme(page, themeArg || p.theme, sharing);
  mainTheme ||= shared;
  const pages = [ad(mainTheme, '', p.main_image, true)], used = [mainTheme];
  for (const v of slides) {
    if (!v.image) fail('a slide has no image');
    const theme = await own(v.theme) || shared;
    used.push(theme);
    pages.push(isDetail(v) ? detail(theme, v) : ad(theme, v.label || v.title, v.image));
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
  fs.writeFileSync(path.join(out, `${code}-themes.json`), JSON.stringify(used));
  await browser.close();
})().catch(error => fail(error.message));
