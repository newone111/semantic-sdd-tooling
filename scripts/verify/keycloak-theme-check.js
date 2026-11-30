#!/usr/bin/env node
/**
 * Arish Keycloak login-theme regression check.
 *
 * Asserts the RENDERED result, not that a stylesheet is linked. Every assertion
 * here exists because a linked-stylesheet check passed while the page was
 * visibly wrong:
 *   - the card spanned the page (theme.properties `styles=` replaced the parent
 *     login.css, dropping `.card-pf { max-width: 500px }`)
 *   - the background never painted at all (the `login-pf` class is on <html>, so
 *     a `body.login-pf { background }` selector matched nothing)
 *   - helper text was invisible (light grey forced onto the white card: 1.15:1)
 *
 * Runs against the ORIGIN (nginx -> Keycloak) so a public edge/WAF cannot make
 * this flaky. Requires Playwright from the repo's node_modules.
 *
 * Usage:
 *   ORIGIN=http://localhost:3080 KC_REALM=veqtoora CLIENT_ID=arish-backend-admin \
 *     node scripts/verify/keycloak-theme-check.js
 *
 * Exit code 0 = all checks passed, 1 = at least one failed.
 */
'use strict';

const playwright = require('playwright');

const ORIGIN = process.env.ORIGIN || 'http://localhost:3080';
const REALM = process.env.KC_REALM || 'veqtoora';
const CLIENT_ID = process.env.CLIENT_ID || 'arish-backend-admin';
const CALLBACK = process.env.REDIRECT_URI || 'https://dev5.vectura-ai.com/oauth/openid/callback';

/** Stock Keycloak / PatternFly primary blues that must not survive theming. */
const STOCK_BLUES = ['rgb(0, 102, 204)', 'rgb(0, 136, 206)', 'rgb(57, 165, 220)'];
/** The Arish accent applied to primary actions. */
const ARISH_TEAL = 'rgb(13, 122, 111)';

let failures = 0;
const pass = (m) => console.log(`  \x1b[32mPASS\x1b[0m ${m}`);
const fail = (m) => {
  failures++;
  console.log(`  \x1b[31mFAIL\x1b[0m ${m}`);
};

function check(message, ok, detail) {
  const suffix = detail ? ` (${detail})` : '';
  if (ok) {
    pass(`${message}${suffix}`);
    return;
  }
  const reason = detail ? ` — ${detail}` : '';
  fail(`${message}${reason}`);
}

const authUrl = (state) =>
  `${ORIGIN}/keycloak/realms/${REALM}/protocol/openid-connect/auth?` +
  new URLSearchParams({
    client_id: CLIENT_ID,
    response_type: 'code',
    scope: 'openid profile email',
    redirect_uri: CALLBACK,
    state,
    code_challenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
    code_challenge_method: 'S256',
  });

const lum = ([r, g, b]) => {
  const f = (c) => {
    c /= 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const contrast = (a, b) => {
  const [L1, L2] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (L1 + 0.05) / (L2 + 0.05);
};
const rgb = (s) => (s.match(/\d+/g) || [0, 0, 0]).slice(0, 3).map(Number);

(async () => {
  const browser = await playwright.chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });

  const imageRequests = [];
  page.on('response', (r) => {
    if (/keycloak-bg|arish-background/.test(r.url())) imageRequests.push(r.url().split('/').pop());
  });

  console.log(`== Arish Keycloak theme check: ${ORIGIN} (realm ${REALM}) ==`);
  await page.goto(authUrl('themecheck'), { waitUntil: 'domcontentloaded', timeout: 60000 });
  await page.waitForSelector('#kc-form-login', { timeout: 45000 });
  await page.waitForTimeout(1500);

  const m = await page.evaluate((stockBlues) => {
    const card = document.querySelector('.card-pf');
    const rect = card.getBoundingClientRect();
    const bg = getComputedStyle(document.body, '::before');
    const ov = getComputedStyle(document.body, '::after');
    const pageEl = document.querySelector('.login-pf-page');
    const logo = pageEl ? getComputedStyle(pageEl, '::before') : null;
    const btn = document.querySelector('#kc-login');
    const bcs = btn ? getComputedStyle(btn) : null;
    const titleEl = document.querySelector('#kc-page-title');

    const stockBlueCount = [...document.querySelectorAll('#kc-content *, .card-pf *')].filter(
      (el) => {
        const c = getComputedStyle(el);
        return [c.color, c.backgroundColor, c.borderTopColor].some((v) => stockBlues.includes(v));
      },
    ).length;

    return {
      vw: window.innerWidth,
      cardW: Math.round(rect.width),
      fits: rect.left >= -1 && rect.right <= window.innerWidth + 1,
      radius: getComputedStyle(card).borderRadius,
      cardBg: getComputedStyle(card).backgroundColor,
      bgImage: bg.backgroundImage,
      bgSize: bg.backgroundSize,
      bgPos: bg.position,
      overlay: ov.backgroundColor,
      logoContent: logo ? logo.content : null,
      logoWidth: logo ? logo.width : null,
      btnBg: bcs ? bcs.backgroundColor : null,
      btnColor: bcs ? bcs.color : null,
      titleColor: titleEl ? getComputedStyle(titleEl).color : null,
      title: titleEl ? titleEl.textContent.trim() : null,
      forms: document.querySelectorAll('#kc-form-login').length,
      hasUser: !!document.querySelector('#username'),
      hasPass: !!document.querySelector('#password'),
      registerLink: !!document.querySelector('#kc-registration'),
      stockBlueCount,
    };
  }, STOCK_BLUES);

  // ── Background: must be the Arish image, not a solid/stock default ────────
  check('background layer uses arish-background.png', /arish-background\.png/.test(m.bgImage));
  check('background is cover-sized', m.bgSize === 'cover', m.bgSize);
  check('background layer is fixed', m.bgPos === 'fixed', m.bgPos);
  check(
    'stock keycloak-bg.png is not requested',
    !imageRequests.includes('keycloak-bg.png'),
    imageRequests.join(',') || 'no background requests',
  );
  check('dark overlay is rgba(0,0,0,0.4)', m.overlay === 'rgba(0, 0, 0, 0.4)', m.overlay);

  // ── Card: compact, centred, legacy Arish look ─────────────────────────────
  check(
    'card width is bounded (legacy 28rem)',
    m.cardW <= 480,
    `${m.cardW}px = ${Math.round((m.cardW / m.vw) * 100)}% of ${m.vw}`,
  );
  check('card fits the viewport', m.fits);
  check('card is rounded', parseFloat(m.radius) >= 8, m.radius);
  check('Arish logo above the card', m.logoContent === '""' && m.logoWidth !== 'auto', m.logoWidth);

  // ── Branding: Arish teal, no stock Keycloak blue ──────────────────────────
  check('submit button uses the Arish teal', m.btnBg === ARISH_TEAL, m.btnBg);
  check('no stock Keycloak blue remains', m.stockBlueCount === 0, `${m.stockBlueCount} element(s)`);

  // ── Readability ───────────────────────────────────────────────────────────
  const cardBg = rgb(m.cardBg);
  check(
    'title contrast >= 4.5:1',
    contrast(rgb(m.titleColor), cardBg) >= 4.5,
    contrast(rgb(m.titleColor), cardBg).toFixed(2),
  );
  check(
    'button label contrast >= 4.5:1',
    contrast(rgb(m.btnColor), rgb(m.btnBg)) >= 4.5,
    contrast(rgb(m.btnColor), rgb(m.btnBg)).toFixed(2),
  );

  // ── Functionality: one credential form, full Keycloak flow intact ─────────
  check('exactly one credential form', m.forms === 1, String(m.forms));
  check('username and password fields present', m.hasUser && m.hasPass);
  check('sign-in title present', /sign in/i.test(m.title || ''), m.title || 'none');
  check('no self-registration link', !m.registerLink);

  await browser.close();
  console.log(`== ${failures} failure(s) ==`);
  process.exit(failures > 0 ? 1 : 0);
})().catch((e) => {
  console.error('theme check crashed:', e.message);
  process.exit(1);
});
