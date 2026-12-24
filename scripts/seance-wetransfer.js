// seance-wetransfer.js (19/12/2026) : télécharge UN transfert WeTransfer public comme un visiteur (navigateur Chromium complet,
// JavaScript et publicités chargés normalement, aucun compte). Cookies : « Tout refuser ». Arrêt si la page signale une expiration
// ou un défi anti-robot (jamais contourné). Usage : node seance-wetransfer.js <lien we.tl> <dossier de sortie>
const fs = require('fs'), path = require('path');
// revue-pm I-1 : tourne sous l'utilisateur media (confinement systemd-run de seance-semaine.sh) avec la copie de /opt/media-navigateur (aucun accès à /root)
const CANDIDATS = [process.env.PLAYWRIGHT_CORE || '', '/opt/media-navigateur/node_modules/playwright-core'];
const pw = require(CANDIDATS.find(p => p && fs.existsSync(p)));
const CHROME = ['/opt/media-navigateur/browsers/chromium-1259/chrome-linux64/chrome'].find(p => fs.existsSync(p));
const [url, dir] = process.argv.slice(2);
// domaine strict : we.tl, wetransfer.com et ses sous-domaines exacts (le lien ET l'adresse finale après redirections)
const hoteOk = u => { try { const x = new URL(u); return x.protocol === 'https:' && (x.hostname === 'we.tl' || x.hostname === 'wetransfer.com' || x.hostname.endsWith('.wetransfer.com')); } catch (e) { return false; } };
if (!hoteOk(url)) { console.error('ERREUR lien hors domaine WeTransfer'); process.exit(6); }
(async () => {
  const b = await pw.chromium.launch({ headless: true, executablePath: CHROME });
  const ctx = await b.newContext({ acceptDownloads: true, locale: 'fr-FR', viewport: { width: 1366, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await p.waitForTimeout(6000);
  if (!hoteOk(p.url())) { console.log('HORS_DOMAINE ' + (() => { try { return new URL(p.url()).hostname; } catch (e) { return '?'; } })()); await b.close(); process.exit(6); }
  const txt = (await p.locator('body').innerText()).replace(/\s+/g, ' ');
  if (/expir|n'est plus disponible|no longer available|supprimé|deleted|introuvable|not found/i.test(txt)) { console.log('EXPIRE'); await b.close(); process.exit(3); }
  if (/captcha|êtes-vous un robot|are you a robot|verify you are human|vérifiez que vous êtes/i.test(txt)) { console.log('DEFI'); await b.close(); process.exit(4); }
  const refus = p.getByRole('button', { name: /^(Tout refuser|Reject all|Refuser)/i }).first();
  if (await refus.count()) { await refus.click().catch(() => {}); await p.waitForTimeout(1500); }
  // écran « Vous y êtes presque » : acceptation des Conditions de service de WeTransfer (geste normal d'un visiteur, sans compte)
  if (/accepter nos Conditions de service|accept our Terms of Service/i.test((await p.locator('body').innerText()))) {
    const cgu = p.getByRole('button', { name: /^(J'accepte|I agree)$/i }).first();
    if (await cgu.count()) { await cgu.click().catch(() => {}); await p.waitForTimeout(4000); }
  }
  const btn = p.getByRole('button', { name: /^(Télécharger|Download)$/i }).first();
  if (!(await btn.count())) { console.log('PAS_DE_BOUTON ' + txt.slice(0, 200)); await b.close(); process.exit(5); }
  const [d] = await Promise.all([p.waitForEvent('download', { timeout: 120000 }), btn.click()]);
  const nom = d.suggestedFilename().replace(/[^A-Za-z0-9._-]+/g, '_').slice(0, 180);
  await d.saveAs(path.join(dir, nom));
  console.log('FICHIER ' + nom);
  await b.close();
})().catch(e => { console.error('ERREUR ' + e.message.split('\n')[0]); process.exit(1); });
