/* liens-tailscale-20261225 : tableau ouvert par Tailscale (nom en .ts.net, HTTPS) : les liens écrits pour le réseau de la maison
   (http://<adresse de la station>:<port>) sont réécrits vers le même nom, en HTTPS, au moment du toucher.
   À la maison, rien ne change. Port 8480 (page) = 8484 par Tailscale. Le lecteur de salon n'est pas joignable par Tailscale : lien laissé tel quel. */
(() => {
  const nom = location.hostname;
  if (!nom.endsWith(".ts.net")) return;
  const PORTS = { 8480: 8484, 8484: 8484, 2586: 2586, 3010: 3010, 3579: 3579, 6767: 6767, 7878: 7878, 7889: 7889, 8282: 8282, 8989: 8989, 9696: 9696, 11011: 11011 };
  const corriger = ev => {
    const a = ev.target && ev.target.closest && ev.target.closest("a[href]");
    if (!a) return;
    let u;
    try { u = new URL(a.href); } catch (e) { return; }
    if (u.protocol !== "http:" || !/^(10|192\.168|172\.(1[6-9]|2\d|3[01]))\./.test(u.hostname) || !PORTS[u.port]) return;
    a.href = `https://${nom}:${PORTS[u.port]}${u.pathname}${u.search}${u.hash}`;
  };
  for (const e of ["pointerdown", "touchstart", "focusin", "click", "auxclick", "contextmenu"]) document.addEventListener(e, corriger, { capture: true, passive: true });
})();
