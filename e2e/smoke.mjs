// Headless smoke test of the rewritten pages against the live E2E backend + Hardhat chain.
import { chromium } from 'playwright-core';
import fs from 'node:fs';

const APP = process.env.E2E_APP || 'http://127.0.0.1:5173';
const API = process.env.E2E_API || 'http://127.0.0.1:8000/api/v1';
const TOKEN_KEY = 'token'; // authService storage keys
const USER_KEY = 'user';
const seed = JSON.parse(fs.readFileSync(new URL('./seed.json', import.meta.url), 'utf8'));
const SHOTS = process.env.E2E_SHOTS || new URL('./shots', import.meta.url).pathname;
fs.mkdirSync(SHOTS, { recursive: true });

async function login(email, password) {
  const r = await fetch(`${API}/auth/login`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ username_or_email: email, password }) });
  if (!r.ok) throw new Error(`login ${email}: ${r.status}`);
  return r.json();
}

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', args: ['--no-sandbox'] });
const failures = [];

async function visit(persona, auth, pages) {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } });
  if (auth) {
    await ctx.addInitScript(([k1, v1, k2, v2]) => { localStorage.setItem(k1, v1); localStorage.setItem(k2, v2); },
      [TOKEN_KEY, auth.access_token, USER_KEY, JSON.stringify(auth.user)]);
  }
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error' && !/tile\.openstreetmap|favicon|ERR_INTERNET|net::ERR/.test(m.text())) errors.push(`console: ${m.text()}`); });
  for (const [path, expectText] of pages) {
    errors.length = 0;
    await page.goto(APP + path, { waitUntil: 'networkidle' });
    await page.waitForTimeout(600);
    const body = await page.locator('body').innerText();
    const ok = expectText.every((t) => body.includes(t));
    const name = `${persona}${path.replace(/[^a-z0-9]+/gi, '_')}`.slice(0, 80);
    await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false });
    const status = ok && errors.length === 0 ? 'PASS' : 'FAIL';
    if (status === 'FAIL') failures.push({ persona, path, missing: expectText.filter((t) => !body.includes(t)), errors: [...errors] });
    console.log(`${status} ${persona.padEnd(8)} ${path}`);
  }
  await ctx.close();
}

const owner = await login('owner@tokenestate.io', 'ownerpassword123');
const buyer = await login('buyer@tokenestate.io', 'buyerpassword123');
const officer = await login('officer@tokenestate.io', 'officerpassword123');
const admin = await login('admin@tokenestate.io', 'adminpassword123');
const pid = seed.property_id;

await visit('public', null, [
  [`/verify/${pid}`, ['Live on-chain checks', 'Record matches the anchored metadata hash', 'Officer attestation', 'Mapped boundary']],
  [`/verify/${seed.property_code}`, ['Hinjewadi Garden Plot']],
]);
await visit('owner', owner, [
  ['/dashboard', ['Deal #']],
  [`/properties/${pid}`, ['Hinjewadi Garden Plot', 'TOKENIZED']],
  ['/transfers', ['Escrow Transfers', 'ACCEPTED']],
  [`/transfers/${seed.transfer_id}`, ['Escrow progress', 'Seller accepted']],
  ['/tokenization', ['Tokenization']],
  ['/properties/register', ['Parcel Details']],
  ['/verification/qr', ['QR Title Verification']],
]);
await visit('buyer', buyer, [
  ['/marketplace', ['Hinjewadi Garden Plot', 'Asking price']],
  ['/transfers', ['ACCEPTED']],
]);
await visit('officer', officer, [
  ['/transfers', ['Awaiting approval', 'Approve transfer']],
  ['/audit', ['Audit Trail', 'Title NFT minted', 'Escrow offer']],
  [`/transactions/${seed.mint_tx}`, ['TitleMinted', 'PropertyTitleNFT']],
  ['/admin/fraud-detection', ['Fraud Intelligence']],
  ['/liens', ['Liens']],
  [`/properties/${pid}`, ['Liens & Caveats']],
]);
await visit('admin', admin, [
  ['/admin/users', ['Users & Roles', 'owner@tokenestate.io']],
]);

// Officer approves the accepted transfer through the UI (relayer action, no MetaMask needed)
{
  const ctx = await browser.newContext();
  await ctx.addInitScript(([k1, v1, k2, v2]) => { localStorage.setItem(k1, v1); localStorage.setItem(k2, v2); },
    [TOKEN_KEY, officer.access_token, USER_KEY, JSON.stringify(officer.user)]);
  const page = await ctx.newPage();
  page.on('dialog', (d) => d.accept('Stamp duty verified (E2E)'));
  await page.goto(`${APP}/transfers/${seed.transfer_id}`, { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: 'Approve transfer' }).click();
  await page.getByText('APPROVED').first().waitFor({ timeout: 30000 });
  await page.getByRole('button', { name: /Complete/ }).click();
  await page.getByText('COMPLETED').first().waitFor({ timeout: 30000 });
  await page.screenshot({ path: `${SHOTS}/officer_completed_transfer.png` });
  const t = await (await fetch(`${API}/transfers/${seed.transfer_id}`, { headers: { Authorization: `Bearer ${officer.access_token}` } })).json();
  console.log(`${t.state === 'COMPLETED' ? 'PASS' : 'FAIL'} officer  approve+complete via UI -> ${t.state}`);
  if (t.state !== 'COMPLETED') failures.push({ persona: 'officer', path: 'approve+complete', errors: [t.state] });
  await ctx.close();
}

await browser.close();
if (failures.length) {
  console.log(JSON.stringify(failures, null, 2));
  process.exit(1);
}
console.log('ALL SMOKE CHECKS PASSED');
