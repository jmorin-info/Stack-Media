# Essais « comme VLC iOS » sur les liens « Sur ce téléphone » (pwa-vlc-20261222). LECTURE SEULE : GET/HEAD avec Range, rien n'est écrit.
# Les jetons ne sont jamais affichés ni enregistrés (remplacés par <JETON>).
import http.client, json, re, socket, ssl, sys, time, threading, urllib.parse
UA = "VLC/3.0.21 LibVLC/3.0.21"
CA_MAISON = "/srv/media-stack/secrets/tls/ca.crt"
BASES = {"lan-http": ("http", "10.0.0.10", 8480, None), "lan-https-ca-systeme": ("https", "10.0.0.10", 8484, "sys"),
         "lan-https-ca-maison": ("https", "10.0.0.10", 8484, "maison"), "ts-https": ("https", "station.exemple.ts.net", 8484, "sys"),
         "ts-http": ("http", "station.exemple.ts.net", 8480, None)}
def ctx(k):
    c = ssl.create_default_context()
    if k == "maison": c = ssl.create_default_context(cafile=CA_MAISON)
    return c
TS_IP = "100.x.y.z"
class TSHTTPS(http.client.HTTPSConnection):
    def connect(self):
        s = socket.create_connection((TS_IP, self.port), self.timeout)
        self.sock = self._context.wrap_socket(s, server_hostname=self.host)
class TSHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.create_connection((TS_IP, self.port), self.timeout)
def cnx(b, delai=60):
    sch, h, p, k = BASES[b]
    if h.endswith(".ts.net"):
        return TSHTTPS(h, p, timeout=delai, context=ctx(k)) if sch == "https" else TSHTTP(h, p, timeout=delai)
    sch, h, p, k = BASES[b]
    return http.client.HTTPSConnection(h, p, timeout=delai, context=ctx(k)) if sch == "https" else http.client.HTTPConnection(h, p, timeout=delai)
def req(b, chemin, meth="GET", rng=None, lire=262144, delai=60):
    t0 = time.time(); r = {"base": b}
    try:
        c = cnx(b, delai); hd = {"User-Agent": UA, "Accept": "*/*", "Connection": "close"}
        if rng: hd["Range"] = rng
        c.request(meth, chemin, headers=hd); rep = c.getresponse(); r["ttfb"] = round(time.time() - t0, 2); r["code"] = rep.status
        r["h"] = {k: rep.getheader(k) for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Location") if rep.getheader(k)}
        n = 0
        if meth != "HEAD":
            t1 = time.time()
            while n < lire:
                x = rep.read(min(65536, lire - n))
                if not x: break
                n += len(x)
            r["lu"] = n; r["mbps"] = round(n * 8 / max(time.time() - t1, 1e-3) / 1e6, 1)
        c.close()
    except ssl.SSLError as e: r["code"] = "TLS"; r["err"] = type(e).__name__ + ":" + str(e)[:80]
    except (OSError, http.client.HTTPException) as e: r["code"] = "ERR"; r["err"] = type(e).__name__ + ":" + str(e)[:80]
    r["t"] = round(time.time() - t0, 2)
    return r
def encodeURIComponent(s): return urllib.parse.quote(s, safe="-_.!~*'()")
def vlc_ios_parse(outer):
    """Reproduit XCallbackURLHandler de VLC iOS : url.query, découpe sur & puis =, components[1].removingPercentEncoding, URL(string:)."""
    q = outer.split("?", 1)[1]
    for e in q.split("&"):
        c = e.split("=")
        if len(c) >= 2 and c[0] == "url":
            v = urllib.parse.unquote(c[1])
            if re.search(r"[\s\"<>\\^`{|}]", v) or re.search(r"[^\x21-\x7e]", v): return None   # URL(string:) refuse (iOS < 17)
            return v
    return None
def masque(s): return re.sub(r"/f/[^/]+/", "/f/<JETON>/", s or "")
def essai(item, bases, complet=True):
    g, i = item["g"], item["id"]
    c = http.client.HTTPConnection("127.0.0.1", 8480, timeout=200)
    c.request("GET", "/w/mobile/info?type=%s&id=%d" % ("movie" if g == "movie" else "ep", i)); d = json.loads(c.getresponse().read() or b"{}"); c.close()
    res = {"g": g, "id": i, "titre": item["titre"], "lien_debrideur": item.get("lien"), "res": item.get("res"), "vcodec": item.get("vcodec"), "acodec": item.get("acodec")}
    if not d.get("ok"):
        res["info"] = d.get("message"); return res
    o = d["original"]; res.update(taille=o["taille"], ext=o["ext"], ici=d["ici"], duree=d.get("duree_txt"), chemin_pwa=masque(o["lien"]))
    lien = o["lien"]; taille = o["taille"]
    outer = "vlc-x-callback://x-callback-url/stream?url=" + encodeURIComponent("https://station.exemple.ts.net:8484" + lien)
    v1 = vlc_ios_parse(outer); res["vlc_parse_ok"] = bool(v1)
    v2 = urllib.parse.unquote(v1) if v1 else None   # si une couche décode deux fois
    res["double_decodage_valide"] = bool(v2 and not re.search(r"[\s\"<>\\^`{|}#?]", urllib.parse.urlsplit(v2).path) and not re.search(r"[^\x21-\x7e]", v2))
    res["essais"] = {}
    for b in bases:
        E = {}
        E["debut"] = req(b, lien, rng="bytes=0-")
        if E["debut"]["code"] in ("TLS",): res["essais"][b] = E; continue
        E["fin"] = req(b, lien, rng="bytes=%d-" % max(0, taille - 2 * 2**20), lire=2 * 2**20)
        E["head"] = req(b, lien, meth="HEAD")
        if complet and b in ("lan-http", "ts-https"):
            E["debit"] = req(b, lien, rng="bytes=%d-" % (taille // 2), lire=12 * 2**20, delai=90)
        if complet and b == "lan-http":
            E["sans_range"] = req(b, lien, lire=65536)
            if v2 and v2 != v1:
                E["double_decode"] = req(b, urllib.parse.urlsplit(v2).path, rng="bytes=0-", lire=65536)
            par = []
            th = [threading.Thread(target=lambda k=k: par.append(req(b, lien, rng="bytes=%d-" % (taille * k // 5), lire=2**20))) for k in range(1, 5)]
            [t.start() for t in th]; [t.join() for t in th]
            E["paralleles"] = sorted(x["code"] if isinstance(x["code"], int) else 0 for x in par)
        res["essais"][b] = E
    return res
if __name__ == "__main__":
    items = json.load(open(sys.argv[1])); bases = sys.argv[2].split(","); out = []
    for it in items:
        r = essai(it, bases, complet=True); out.append(r)
        e = r.get("essais", {})
        print(r["id"], r["titre"][:34], "|", " ".join("%s:%s/%s/%s%s" % (b, x.get("debut", {}).get("code"), x.get("fin", {}).get("code"), x.get("head", {}).get("code"),
              ("/%sMb/s" % x["debit"].get("mbps")) if "debit" in x else "") for b, x in e.items()), r.get("info", ""), flush=True)
        json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False, indent=1)
