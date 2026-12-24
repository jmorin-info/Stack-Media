"""socle-20261224 (constat 5) : seuils d'espace partagés (config/seuils-espace.json), lus par toutes les tâches qui alertent ou s'arrêtent
sur la place libre. Règle tenue ici : l'alerte arrive avant les arrêts (alerte_go relevé au-dessus de arret_go si le fichier dit le contraire).
Fichier absent ou illisible : valeurs par défaut ci-dessous (les mêmes que le fichier livré). Aucune écriture, aucun réseau."""
import json, os

FICHIER = os.environ.get("MEDIA_SEUILS_ESPACE", os.path.join(os.environ.get("MEDIA_STACK_RACINE", "/srv/media-stack"), "config", "seuils-espace.json"))
DEFAUT = {"trident": {"arret_go": 300, "alerte_go": 400},
          "pool": {"marge_go": 200, "alerte_libre_pct": 16, "arret_facultatif_go": 800, "arret_remplacements_go": 600,
                   "garde_office_go": 500, "arret_essentiel_go": 300}}
# socle-coherence-20261224 : UNE échelle pour le WD (Go libres), du premier arrêt au dernier ; l'alerte (16 % ≈ 960 Go) arrive avant tout arrêt :
#   arret_facultatif_go    800  ARTE (téléchargements), montées de qualité (file-remux, qualite-audit, son-animation)  -> s'arrêtent en premier
#   arret_remplacements_go 600  remplacements de correction automatiques (file-remux pour un fichier tronqué, une langue, le son)
#   garde_office_go        500  « Ma liste » gardée d'office après un lien périmé (liens-veille)
#   arret_essentiel_go     300  rapatriement demandé par jmorin (= marge_go 200 + minfreespace mergerfs 100), relance d'un lien mort -> en dernier
ECHELLE_POOL = ("arret_facultatif_go", "arret_remplacements_go", "garde_office_go", "arret_essentiel_go")


def lire(fichier=None):
    d = {k: dict(v) for k, v in DEFAUT.items()}
    try:
        brut = json.load(open(fichier or FICHIER, encoding="utf-8"))
        for disque, valeurs in d.items():
            for cle in valeurs:
                v = (brut.get(disque) or {}).get(cle)
                if isinstance(v, (int, float)) and v >= 0:
                    valeurs[cle] = v
    except (OSError, ValueError, AttributeError):
        pass
    t = d["trident"]
    if t["alerte_go"] <= t["arret_go"]:
        t["alerte_go"] = t["arret_go"] + 50
    return d


def pool_arret_go(classe):
    """Seuil d'arrêt du WD pour une classe : « qualite » (facultatif), « defaut » (corrections automatiques), « office », « essentiel »."""
    p = lire()["pool"]
    return float(p[{"qualite": "arret_facultatif_go", "defaut": "arret_remplacements_go", "office": "garde_office_go"}.get(classe, "arret_essentiel_go")])


def echelle_ok(taille_pool_go, fichier=None):
    """(ok, détail) : alerte au-dessus du premier arrêt, arrêts dans l'ordre voulu."""
    p = lire(fichier)["pool"]
    v = [p[k] for k in ECHELLE_POOL]
    alerte = p["alerte_libre_pct"] / 100.0 * taille_pool_go
    ok = all(a > b for a, b in zip(v, v[1:])) and alerte > v[0]
    return ok, "alerte %.0f Go > %s" % (alerte, " > ".join("%s %d" % (k.replace("_go", ""), p[k]) for k in ECHELLE_POOL))


def trident_arret_go():
    return lire()["trident"]["arret_go"]


def trident_alerte_go():
    return lire()["trident"]["alerte_go"]


if __name__ == "__main__":       # affichage pour un script shell : « clé=valeur » par ligne (aucun secret ici)
    for disque, valeurs in lire().items():
        for cle, v in valeurs.items():
            print("%s_%s=%s" % (disque, cle, int(v) if float(v).is_integer() else v))


def garde_remplacements(fichier=None):
    """socle-suite-20261224 : disque surveillé par la garde d'espace des remplacements « meilleure version » : « pool » (en service : l'ancien
    fichier part dans la corbeille Radarr/Sonarr du pool, la nouvelle version arrive en lien) ou « trident » (règle d'avant, retour arrière)."""
    try:
        v = (json.load(open(fichier or FICHIER, encoding="utf-8")).get("remplacements") or {}).get("garde")
    except (OSError, ValueError, AttributeError):
        v = None
    return v if v in ("pool", "trident") else "pool"
