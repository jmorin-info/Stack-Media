# -*- coding: utf-8 -*-
"""photos_profil : photo d'un profil du foyer (02/01/2027, demande du propriétaire : « choisir ou importer une photo de profil »).
Appelé par foyer.route (stdlib seule) :
  GET  /w/profils/photo?id=<profil>&v=<empreinte>   -> image/jpeg, ou 404 (la page garde alors l'initiale)
  POST /w/profils/photo {id, photo: "data:image/jpeg;base64,…" | ""}   -> pose, ou retire si vide ; adultes seulement (ni Enfants, ni invité)
La page envoie un carré JPEG déjà recadré et redessiné (avatars.js) ; ici on vérifie quand même tout : base64 strict, vrai JPEG, côté de 64 à 512 px,
150 Ko au plus, et les métadonnées (EXIF : lieu, appareil) sont retirées. Fichier : <profils>/photos/<id>.jpg, écriture atomique ; l'empreinte est
gardée dans profils.json (champ « photo »). Rien ne sort de la maison."""
import base64, binascii, hashlib, os, re

MAX_JPEG, MAX_CORPS, COTE = 150 * 1024, 220 * 1024, (64, 512)
PREFIXE = "data:image/jpeg;base64,"
ID = re.compile(r"[a-z][a-z0-9-]{0,23}")


def propre(b):
    """-> JPEG sans métadonnées (APP1 à APP15, commentaires), ou None si ce n'est pas un JPEG sain de taille permise."""
    if len(b) > MAX_JPEG or b[:2] != b"\xff\xd8" or b[-2:] != b"\xff\xd9":
        return None
    out, i, vu = bytearray(b"\xff\xd8"), 2, False
    while i + 4 <= len(b):
        if b[i] != 0xFF:
            return None
        m, n = b[i + 1], int.from_bytes(b[i + 2:i + 4], "big")
        if n < 2 or i + 2 + n > len(b) or m in (0x00, 0x01, 0xFF) or 0xD0 <= m <= 0xD9:
            return None
        if m in (0xC0, 0xC1, 0xC2):
            if n < 8 or vu:
                return None
            h, w = int.from_bytes(b[i + 5:i + 7], "big"), int.from_bytes(b[i + 7:i + 9], "big")
            if not (COTE[0] <= w <= COTE[1] and COTE[0] <= h <= COTE[1]):
                return None
            vu = True
        if m == 0xDA:
            return bytes(out + b[i:]) if vu else None
        if not (0xE1 <= m <= 0xEF or m == 0xFE):
            out += b[i:i + 2 + n]
        i += 2 + n
    return None


def decoder(s):
    if not isinstance(s, str) or not s.startswith(PREFIXE) or len(s) > MAX_CORPS:
        return None
    try:
        return propre(base64.b64decode(s[len(PREFIXE):], validate=True))
    except (binascii.Error, ValueError):
        return None


def fichier(dossier, pid):
    return os.path.join(dossier, "photos", pid + ".jpg")


def poser(f, pid, photo):
    """f : module foyer. -> (code HTTP, réponse)."""
    if not isinstance(pid, str) or not ID.fullmatch(pid) or not isinstance(photo, str):
        return 400, {"ok": False, "message": "Cette photo n'a pas été comprise."}
    b = decoder(photo) if photo else None
    if photo and b is None:
        return 400, {"ok": False, "message": "Cette image ne convient pas. Essaie avec une autre photo."}
    with f.VERROU:
        import json
        d = json.loads(json.dumps(f.registre()))
        p = next((x for x in d["profils"] if x.get("id") == pid), None)
        if not p:
            return 404, {"ok": False, "message": "Profil inconnu."}
        ch = fichier(f.DOSSIER, pid)
        if b:
            os.makedirs(os.path.dirname(ch), exist_ok=True)
            with open(ch + ".tmp", "wb") as g:
                g.write(b)
            os.replace(ch + ".tmp", ch)
            p["photo"] = hashlib.sha1(b).hexdigest()[:10]
        else:
            p.pop("photo", None)
        f._ecrire("profils.json", d)
        f._CACHE["t"] = 0
        if not b:
            try:
                os.remove(ch)
            except FileNotFoundError:
                pass
        return 200, {"ok": True, "photo": p.get("photo") or "", "message": "Photo enregistrée." if b else "Photo retirée."}


def route(f, h, meth):
    """Droits d'écriture vérifiés par foyer.route avant l'appel en POST."""
    if meth == "GET":
        import urllib.parse
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(h.path).query))
        p = f.trouver(q.get("id") or "")
        try:
            if not p or not p.get("photo") or not ID.fullmatch(p["id"]):
                raise OSError
            with open(fichier(f.DOSSIER, p["id"]), "rb") as g:
                b = g.read(MAX_JPEG + 1)
        except OSError:
            h.envoyer(404, {"ok": False, "message": "Pas de photo."})
            return True
        h.envoyer(200, b, "image/jpeg", "private, max-age=31536000, immutable" if q.get("v") == p["photo"] else "no-cache")
        return True
    c = h.corps_json(maxi=MAX_CORPS) or {}
    code, r = poser(f, c.get("id"), c.get("photo"))
    h.envoyer(code, r)
    return True
