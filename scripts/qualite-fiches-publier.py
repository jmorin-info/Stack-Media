#!/usr/bin/env python3
"""Publie un INSTANTANÉ (lecture seule) de la base qualité de la station (config/qualite/etat.db, table « sonde » : Dolby Vision réel
profil 5/7-FEL/7-MEL/8, HDR, définition, codec lus dans le fichier) vers config/demandes/data/qualite-fiches.json, que la route
GET /api/qualite/fiche (config/demandes/app/techinfo.py, jeton comme /api/demandes) sert au panneau « Infos techniques » de la box.
Clé = nom de fichier (basename) ; la taille sert de contrôle. Écriture atomique ; ne modifie jamais etat.db (ouverture ?mode=ro).
Lancé en ExecStartPost de media-qualite-dv.service (drop-in fiches.conf) et à la main.   usage : qualite-fiches-publier.py [--retour]"""
import json, os, sqlite3, sys, time
BASE = '/srv/media-stack/config/qualite/etat.db'; SORTIE = '/srv/media-stack/config/demandes/data/qualite-fiches.json'
if '--retour' in sys.argv:
    try: os.remove(SORTIE); print('instantané retiré : la route répond « pas de fiche »')
    except OSError: pass
    sys.exit(0)
con = sqlite3.connect('file:%s?mode=ro' % BASE, uri=True, timeout=20)
fiches = {}
for chemin, taille, dv, hdr, haut, codec, err, date in con.execute('SELECT chemin, taille, dv, hdr, hauteur, codec, erreur, date FROM sonde ORDER BY date'):
    if err: continue
    fiches[os.path.basename(chemin)] = {'taille': taille, 'dv': dv or '', 'hdr': hdr or '', 'hauteur': haut, 'codec': codec or '', 'date': date or ''}
tmp = SORTIE + '.tmp'
with open(tmp, 'w', encoding='utf-8') as f: json.dump({'maj': int(time.time()), 'fiches': fiches}, f, ensure_ascii=False)
os.chmod(tmp, 0o644); os.replace(tmp, SORTIE); print(len(fiches), 'fiche(s) publiée(s)')
