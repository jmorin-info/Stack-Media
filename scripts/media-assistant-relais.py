#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""media-assistant-relais : relais étroit entre le conteneur media-demandes et Ollama de la station (assistant cinéma, 19/12/2026).

Pourquoi un relais : Ollama écoute sur 127.0.0.1:11434 (configuration de la station, NON modifiée) et la pile média est cloisonnée
(nftables inet media_isolement : br-media -> hôte refusé). Plutôt que d'ouvrir un port de l'hôte au réseau Docker, ce relais écoute sur
une SOCKET UNIX (/run/media-assistant/relais.sock, 0660 media:media) montée dans le seul conteneur media-demandes.
Aucun port, aucune règle de pare-feu, Ollama jamais exposé au réseau local.

Ce que le relais accepte (et rien d'autre) :
  GET  /etat  -> {pret, raison, modele, charge}       (le GPU est-il libre pour l'assistant ?)
  POST /chat  {messages:[{role,content}], schema:{…}, max_jetons} -> {ok, contenu, duree_s, charge_s, jetons} | 503 {ok:false, occupe}
  POST /chauffe -> charge le modèle (prompt vide, même keep_alive court) si le GPU est libre ; sans effet sinon
Il impose : le modèle (ASSISTANT_MODELE), think=false, sortie JSON contrainte par le schéma, num_ctx court, keep_alive COURT
(ASSISTANT_KEEP_ALIVE, défaut 30 s : la VRAM est rendue après usage), une seule requête à la fois, un délai maximal.
Il n'expose AUCUNE autre route d'Ollama (pas de pull, delete, create, copy, show…) : le conteneur ne peut ni installer ni supprimer de modèle.

Priorité au travail de la station : la requête est REFUSÉE (503, l'assistant répond alors par la recherche classique) si
  - un autre modèle est chargé dans Ollama (agents, Open WebUI, si-team…), ou notre modèle chargé par quelqu'un d'autre ;
  - ComfyUI (génération d'images) a une image en cours ou en attente (lecture de 127.0.0.1:8189/queue, sans réveiller le socket 8188) ;
  - la mémoire vidéo libre est insuffisante pour charger le modèle ;
  - le GPU est déjà fortement occupé.
Journal : durées et décisions seulement, jamais le texte des demandes ni des réponses.
Mesures (ia-autour-20261225) : la sortie normale de l'unité est coupée (StandardOutput=null, 24/12) ; le relais tient donc son PROPRE journal
borné (ASSISTANT_MESURES/relais.log, 512 Kio, 3 fichiers au plus) et un compteur par jour (compteurs.json : appels, réussites, refus par raison,
délais dépassés, démarrages à froid, durées), relu par scripts/intelligence/assistant_mesures.py. Aucun texte de demande ni de réponse.
Lancement : unité systemd media-assistant.service (utilisateur media)."""
import json, os, socket, socketserver, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler

E = os.environ
SOCK = E.get("ASSISTANT_SOCK", "/run/media-assistant/relais.sock")
OLLAMA = E.get("ASSISTANT_OLLAMA", "http://127.0.0.1:11434")
MODELE = E.get("ASSISTANT_MODELE", "qwen3:14b")      # revue-pm M-19 : même valeur que l'unité
KEEP = E.get("ASSISTANT_KEEP_ALIVE", "30s")      # revue-pm I-5 : 30 s (les mesures de assistant-mesures.py supposent 30 s)
NUM_CTX = int(E.get("ASSISTANT_NUM_CTX", "6144"))
DELAI = float(E.get("ASSISTANT_DELAI", "25"))
BESOIN_VRAM = int(E.get("ASSISTANT_BESOIN_VRAM_MIO", "10800"))     # mesuré : 8,5 Gio de modèle + contexte court + marge
GPU_FORCE = E.get("ASSISTANT_GPU_SYSFS", "")                       # chemin imposé (essais) ; sinon recherche par fournisseur et mémoire
COMFY = E.get("ASSISTANT_COMFY", "127.0.0.1:8189")                  # port interne de ComfyUI (8188 est un socket d'activation : jamais appelé)
GPU_OCCUPE_PCT = int(E.get("ASSISTANT_GPU_OCCUPE_PCT", "70"))
UN_SEUL = threading.Lock()
CHAUFFE = threading.Lock()          # préchauffage en cours : une vraie demande l'attend (10 s au plus) au lieu d'être refusée
DERNIER = {"t": 0.0}
MESURES = E.get("ASSISTANT_MESURES", "/var/lib/media-assistant")     # StateDirectory de l'unité
JOURNAL_MAX, JOURNAL_FICHIERS = 512 * 1024, 3
FROID_S = 1.0                       # chargement du modèle de plus d'une seconde = démarrage à froid
DUREES_MAX, JOURS_GARDES = 3000, 40
_MES = threading.Lock()


def _journal_fichier(ligne):
    """Journal borné du relais : rotation à JOURNAL_MAX, JOURNAL_FICHIERS fichiers au plus. Jamais d'exception."""
    try:
        f = os.path.join(MESURES, "relais.log")
        if os.path.exists(f) and os.path.getsize(f) > JOURNAL_MAX:
            for i in range(JOURNAL_FICHIERS - 1, 0, -1):
                a = f + ("" if i == 1 else ".%d" % (i - 1))
                if os.path.exists(a):
                    os.replace(a, "%s.%d" % (f, i))
        with open(f, "a", encoding="utf-8") as h:
            h.write(ligne + "\n")
    except OSError:
        pass


def log(m):
    ligne = time.strftime("%Y-%m-%d %H:%M:%S ") + m
    print(ligne, flush=True)
    with _MES:
        _journal_fichier(ligne)


def compter(evenement, duree=None, charge=None, raison=None):
    """Compteur du jour (compteurs.json) : evenement = ok | refus | delai | echec | chauffe. Dates en nombre (epoch de minuit)."""
    with _MES:
        f = os.path.join(MESURES, "compteurs.json")
        try:
            with open(f, encoding="utf-8") as h:
                d = json.load(h)
        except (OSError, ValueError):
            d = {}
        jours = d.get("jours") if isinstance(d.get("jours"), dict) else {}
        t = time.localtime()
        minuit = int(time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1)))
        j = jours.setdefault(str(minuit), {"appels": 0, "ok": 0, "refus": {}, "delais": 0, "echecs": 0, "froids": 0, "chauffes": 0,
                                           "durees": [], "charges": []})
        if evenement == "chauffe":
            j["chauffes"] += 1
        else:
            j["appels"] += 1
            if evenement == "ok":
                j["ok"] += 1
                if duree is not None and len(j["durees"]) < DUREES_MAX:
                    j["durees"].append(round(duree, 2))
                if charge is not None and charge > FROID_S:
                    j["froids"] += 1
                    if len(j["charges"]) < DUREES_MAX:
                        j["charges"].append(round(charge, 2))
            elif evenement == "refus":
                j["refus"][raison or "?"] = j["refus"].get(raison or "?", 0) + 1
            elif evenement == "delai":
                j["delais"] += 1
            else:
                j["echecs"] += 1
        garder = sorted(jours, key=int)[-JOURS_GARDES:]
        d = {"forme": "jours{epoch minuit: {appels, ok, refus{raison: n}, delais, echecs, froids, chauffes, durees[s], charges[s]}}",
             "maj": int(time.time()), "modele": MODELE, "jours": {k: jours[k] for k in garder}}
        try:
            tmp = f + ".tmp"
            with open(tmp, "w", encoding="utf-8") as h:
                json.dump(d, h, separators=(",", ":"))
            os.replace(tmp, f)
        except OSError:
            pass


def keep_s():
    k = KEEP.strip().lower()
    try:
        return float(k[:-1]) * {"s": 1, "m": 60, "h": 3600}[k[-1]] if k[-1] in "smh" else float(k)
    except (ValueError, KeyError, IndexError):
        return 30.0


def trouver_gpu():
    """revue-pm I-5 : la carte n'est plus « card1 » en dur (la numérotation peut s'inverser au redémarrage, l'iGPU de 512 Mo est card0) :
    on prend, parmi /sys/class/drm/card*/device au fournisseur AMD (0x1002), celle qui a le PLUS de VRAM. None si rien de lisible."""
    if GPU_FORCE:
        return GPU_FORCE
    meilleur, taille = None, 0
    try:
        cartes = sorted(os.listdir("/sys/class/drm"))
    except OSError:
        return None
    for c in cartes:
        if not c.startswith("card") or "-" in c:
            continue
        d = "/sys/class/drm/%s/device" % c
        try:
            with open(d + "/vendor") as f:
                if f.read().strip().lower() != "0x1002":
                    continue
            with open(d + "/mem_info_vram_total") as f:
                t = int(f.read().strip())
        except (OSError, ValueError):
            continue
        if t > taille:
            meilleur, taille = d, t
    return meilleur


_GPU_ERREUR = {"vu": False}


def lire_sys(nom):
    g = trouver_gpu()
    if not g:
        return None
    try:
        with open(os.path.join(g, nom)) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def ollama_ps():
    with urllib.request.urlopen(OLLAMA + "/api/ps", timeout=3) as r:
        return json.loads(r.read()).get("models") or []


def comfy_occupe():
    h, p = COMFY.rsplit(":", 1)
    s = socket.socket()
    s.settimeout(0.5)
    try:
        s.connect((h, int(p)))
    except OSError:
        return False                  # ComfyUI arrêté : rien à protéger
    finally:
        s.close()
    try:
        with urllib.request.urlopen("http://%s/queue" % COMFY, timeout=2) as r:
            q = json.loads(r.read())
        return bool(q.get("queue_running") or q.get("queue_pending"))
    except Exception:
        return True                   # ComfyUI en marche mais muet : on suppose qu'il travaille


def etat():
    """-> (pret, raison, notre_modele_charge)"""
    try:
        ps = ollama_ps()
    except Exception:
        return False, "ollama injoignable", False
    nous = False
    for m in ps:
        if m.get("name") != MODELE and m.get("model") != MODELE:
            return False, "un modèle de la station est en mémoire", False
        if time.time() - DERNIER["t"] > keep_s() + 20:
            return False, "notre modèle est utilisé par la station", False
        nous = True
    if comfy_occupe():
        return False, "génération d'images en cours", nous
    if not nous:
        tot, used = lire_sys("mem_info_vram_total"), lire_sys("mem_info_vram_used")
        if not tot or used is None:
            # revue-pm I-5 : mesure impossible = REFUS explicite (la page retombe sur la recherche classique), jamais « on laisse passer »
            if not _GPU_ERREUR["vu"]:
                log("GPU ILLISIBLE : VRAM introuvable (aucune carte AMD avec mem_info_vram_total) : l'assistant refuse tant que la mesure est impossible")
                _GPU_ERREUR["vu"] = True
            return False, "mémoire vidéo illisible", False
        _GPU_ERREUR["vu"] = False
        if (tot - used) // 2**20 < BESOIN_VRAM:
            return False, "mémoire vidéo occupée", False
        b = [lire_sys("gpu_busy_percent") for _ in range(3) if time.sleep(0.05) is None]
        b = [x for x in b if x is not None]
        if not b:
            return False, "occupation du GPU illisible", False
        if sum(b) / len(b) >= GPU_OCCUPE_PCT:
            return False, "GPU occupé", False
    return True, "", nous


def valider(c):
    if not isinstance(c, dict):
        raise ValueError("corps")
    ms = c.get("messages")
    if not isinstance(ms, list) or not 1 <= len(ms) <= 14:
        raise ValueError("messages")
    tot = 0
    for m in ms:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("message")
        tot += len(m["content"])
    if tot > 30000:
        raise ValueError("trop long")
    sch = c.get("schema")
    if not isinstance(sch, dict) or len(json.dumps(sch)) > 12000:
        raise ValueError("schema")
    mx = int(c.get("max_jetons") or 400)
    return [{"role": m["role"], "content": m["content"]} for m in ms], sch, max(50, min(mx, 600))


def chat(messages, schema, max_jetons):
    corps = {"model": MODELE, "messages": messages, "format": schema, "stream": False, "think": False, "keep_alive": KEEP,
             "options": {"num_ctx": NUM_CTX, "temperature": 0.1, "num_predict": max_jetons}}
    t = time.time()
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=DELAI) as r:
        d = json.loads(r.read())
    DERNIER["t"] = time.time()
    return {"ok": True, "contenu": (d.get("message") or {}).get("content") or "", "duree_s": round(time.time() - t, 2),
            "charge_s": round((d.get("load_duration") or 0) / 1e9, 2), "jetons": d.get("eval_count") or 0}


def chauffer():
    corps = {"model": MODELE, "prompt": "", "stream": False, "keep_alive": KEEP}
    req = urllib.request.Request(OLLAMA + "/api/generate", json.dumps(corps).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        r.read()
    DERNIER["t"] = time.time()


class H(BaseHTTPRequestHandler):
    server_version = "media-assistant"

    def log_message(self, *a):
        pass

    def envoyer(self, code, d):
        b = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        try:
            self.end_headers()
            self.wfile.write(b)
        except OSError:      # pwa-bugs-20261222 : media-demandes n'attend plus (préchauffage : 3 s ; délai dépassé) : pas de trace dans le journal
            self.close_connection = True

    def do_GET(self):
        if self.path != "/etat":
            return self.envoyer(404, {"ok": False})
        pret, raison, charge = etat()
        if UN_SEUL.locked():
            pret, raison = False, "une demande est déjà en cours"
        self.envoyer(200, {"pret": pret, "raison": raison, "modele": MODELE, "charge": charge})

    def do_POST(self):
        if self.path == "/chauffe":
            if UN_SEUL.locked() or not CHAUFFE.acquire(blocking=False):
                return self.envoyer(200, {"ok": False})
            try:
                pret, raison, charge = etat()
                if not pret or charge:
                    return self.envoyer(200, {"ok": False, "raison": raison})
                t = time.time()
                try:
                    chauffer()
                except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
                    log("préchauffage : échec")
                    compter("echec")
                    return self.envoyer(200, {"ok": False})
                log("préchauffage : modèle chargé en %.1f s" % (time.time() - t))
                compter("chauffe")
                return self.envoyer(200, {"ok": True})
            finally:
                CHAUFFE.release()
        if self.path != "/chat":
            return self.envoyer(404, {"ok": False})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64000:
                raise ValueError("taille")
            ms, sch, mx = valider(json.loads(self.rfile.read(n) or b"{}"))
        except (ValueError, TypeError):
            return self.envoyer(400, {"ok": False, "erreur": "requête invalide"})
        t_att = time.time()
        while CHAUFFE.locked() and time.time() - t_att < 10:
            time.sleep(0.1)
        if not UN_SEUL.acquire(blocking=False):
            log("refus : une demande est déjà en cours")
            compter("refus", raison="une demande est déjà en cours")
            return self.envoyer(503, {"ok": False, "occupe": "une demande est déjà en cours"})
        try:
            pret, raison, _ = etat()
            if not pret:
                log("refus : %s" % raison)
                compter("refus", raison=raison)
                return self.envoyer(503, {"ok": False, "occupe": raison})
            try:
                r = chat(ms, sch, mx)
            except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
                log("échec : %s" % type(e).__name__)
                delai = isinstance(e, (socket.timeout, TimeoutError)) or isinstance(getattr(e, "reason", None), (socket.timeout, TimeoutError))
                compter("delai" if delai else "echec")
                return self.envoyer(503, {"ok": False, "occupe": "délai dépassé ou modèle indisponible"})
            log("ok : %.2f s (chargement %.2f s, %d jetons)" % (r["duree_s"], r["charge_s"], r["jetons"]))
            compter("ok", r["duree_s"], r["charge_s"])
            return self.envoyer(200, r)
        finally:
            UN_SEUL.release()


class Serveur(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        s, _ = self.socket.accept()
        return s, ("conteneur", 0)


def main():
    d = os.path.dirname(SOCK)
    os.makedirs(d, exist_ok=True)
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    old = os.umask(0o117)
    srv = Serveur(SOCK, H)
    os.umask(old)
    os.chmod(SOCK, 0o660)
    log("prêt : %s -> %s, modèle %s, keep_alive %s, contexte %d" % (SOCK, OLLAMA, MODELE, KEEP, NUM_CTX))
    srv.serve_forever()


if __name__ == "__main__":
    main()
