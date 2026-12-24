#!/usr/bin/env python3
"""demandes-hote-etat.py (pwa-qualite-20261223) : publie pour la page « Mes demandes » (conteneur media-demandes, qui ne voit ni scripts/ ni
prowlarr.db) deux informations calculées SUR LA STATION par les bibliothèques communes, sans les dupliquer :
  1. le budget commun des indexeurs : qualite_lib.budget_requetes(cout, fond=True) -> config/demandes/data/hote-etat.json
     (lu par dispo.py : la passe de vérification de la nuit et les vérifications de fond de sorties.py attendent quand le budget est épuisé ;
     les vérifications demandées par jmorin, fiche ouverte, ne sont jamais freinées) ;
  2. l'interrupteur des heures calmes : config/nuit-calme.off (nuit_calme.INTERRUPTEUR) recopié en config/demandes/data/nuit-calme.off
     (le conteneur importe scripts/nuit_calme.py monté en lecture seule et lit l'interrupteur à cet endroit).
Aucun secret lu ni écrit (prowlarr.db ouvert en lecture seule par qualite_lib). Minuterie : media-demandes-hote-etat.timer (chaque minute).
usage : python3 -I scripts/demandes-hote-etat.py --simuler | --appliquer"""
import json, os, sys, time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.join(ICI, "qualite"))
import nuit_calme            # noqa: E402
import qualite_lib as ql     # noqa: E402

DATA = "/srv/media-stack/config/demandes/data"
SORTIE = DATA + "/hote-etat.json"
MIROIR = DATA + "/nuit-calme.off"
COUT = 2          # une vérification de disponibilité = au plus 2 recherches par indexeur


def etat():
    ok, detail = ql.budget_requetes(COUT, fond=True)
    return {"maj": int(time.time()), "budget_fond_ok": bool(ok), "budget_detail": detail, "plafond_fond": ql.plafond_fond(),
            "nuit_calme_coupe": os.path.exists(nuit_calme.INTERRUPTEUR)}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("--simuler", "--appliquer"):
        print(__doc__)
        return 2
    e = etat()
    if sys.argv[1] == "--simuler":
        print(json.dumps(e, ensure_ascii=False))
        print("miroir de l'interrupteur :", "à poser" if e["nuit_calme_coupe"] and not os.path.exists(MIROIR) else
              "à retirer" if not e["nuit_calme_coupe"] and os.path.exists(MIROIR) else "inchangé")
        return 0
    tmp = SORTIE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    st = os.stat(DATA)
    os.chown(tmp, st.st_uid, st.st_gid)          # même propriétaire que le dossier de la page (media)
    os.replace(tmp, SORTIE)
    if e["nuit_calme_coupe"] and not os.path.exists(MIROIR):
        open(MIROIR, "w").close()
        os.chown(MIROIR, st.st_uid, st.st_gid)
    elif not e["nuit_calme_coupe"] and os.path.exists(MIROIR):
        os.remove(MIROIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
