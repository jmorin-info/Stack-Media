#!/usr/bin/env bash
# versions-kodi.sh : pose sur la box AM6B+ l'entrée « Choisir la version » de l'add-on Mes demandes (pwa-versions-20261222).
#
# Ce qui est posé (et rien d'autre ; le reste du kit, dont « Noter », n'est PAS déployé par ce script) :
#   - plugin.video.mes.demandes/contexte_versions.py (copie du kit) ;
#   - addon.xml de la BOX : une entrée de menu contextuel « Choisir la version » (film, épisode, saison de la bibliothèque, jamais en profil Enfants),
#     version de l'add-on +0.0.1 (pour que Kodi relise le manifeste) ;
#   - strings.po (fr, en) de la BOX : le libellé 30107 ;
#   - actions.py de la BOX (menu d'actions maison, appui long) : l'entrée « Choisir la version », si ce menu est présent ;
#   - mots de la PWA demandés par l'agent du design TV (plan/design-tv-20261222/DIRECTION.md L4 / L5), mêmes remplacements que le kit :
#     demandes_etat.py (états courts « À venir » / « Pas encore trouvé ») et plugin.video.stream.alldebrid/resolve.py (« Demander », « Me prévenir »,
#     « Pas encore disponible »), version de chaque add-on modifié +0.0.1.
#   Les fichiers de la box sont modifiés par insertion (ce qui est déjà sur la box est gardé tel quel), pas remplacés par ceux du kit.
#   Puis UpdateLocalAddons et désactivation / réactivation de l'add-on (relit les entrées de menu). Aucun ReloadSkin (inutile ici).
#
# Modes :
#   --simuler    LECTURE SEULE : contrôles de la box et différences qui seraient écrites (rien n'est écrit).
#   --appliquer  box libre (aucune lecture, pause comprise, et 120 s sans appui), sous KODI-VERROU (pris ici, rendu à la fin) ;
#                dmesg contrôlé avant et après ; copie sur la box /storage/backup-claude-<TS>-versions/ et sur la station
#                /var/lib/autre-service/sauvegardes/versions-20261222/box-<TS>/avant.tar.
#   --retour TS  remet les fichiers de la sauvegarde TS (mêmes gardes) et retire contexte_versions.py.
# Jamais : lecture lancée, état vu / points de reprise, CEC, changement de profil, VideoLibrary.Clean, advancedsettings.xml, /flash, `paste`.
# Secrets jamais affichés (mot de passe SSH par SSH_ASKPASS, fichier temporaire 600 en mémoire).
set -euo pipefail
P=/srv/media-stack; KIT=$P/plan/am6b/kit/plugin.video.mes.demandes; V=$P/KODI-VERROU; RPC=$P/outils/box/kodi-rpc.py
SB=/var/lib/autre-service/sauvegardes/versions-20261222
ADR=/storage/.kodi/addons; AD=$ADR/plugin.video.mes.demandes; MD=plugin.video.mes.demandes; SA=plugin.video.stream.alldebrid
FICS="$MD/addon.xml $MD/actions.py $MD/demandes_etat.py $MD/resources/language/resource.language.fr_fr/strings.po $MD/resources/language/resource.language.en_gb/strings.po $SA/addon.xml $SA/resolve.py"
MODE=${1:-}; ARG=${2:-}
case $MODE in --simuler|--appliquer) [[ $# -eq 1 ]] ;; --retour) [[ $ARG =~ ^[0-9]{8}-[0-9]{6}$ ]] ;; *) false ;; esac ||
  { echo "usage : $0 --simuler | --appliquer | --retour AAAAMMJJ-HHMMSS" >&2; exit 2; }
TS=$(date +%Y%m%d-%H%M%S)
TMP=$(mktemp -d /dev/shm/versions-kodi.XXXXXX); chmod 700 "$TMP"; PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q "^versions-kodi pid $$ " "$V" 2>/dev/null && rm -f "$V"; rm -rf "$TMP"; exit $rc; }
trap fin EXIT; trap 'exit 143' TERM INT
grep -m1 '^COREELEC_PASSWORD=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n' > "$TMP/pw"; chmod 600 "$TMP/pw"
printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
H=$(grep -m1 '^COREELEC_HOST=' $P/secrets/media.env | cut -d= -f2- | tr -d '\r\n')
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o UserKnownHostsFile=$P/config/kodi-ssh/known_hosts \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR \
  -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 root@"$H" "$@"; }
rpc() { python3 -I "$RPC" "$@"; }
dit() { echo "  $*"; }
lecture_vide() { rpc Player.GetActivePlayers | grep -q '"result": \[\]'; }
box_libre() { lecture_vide && python3 -I -c "import sys; sys.path.insert(0,'$P/scripts'); import lib_commun as lc; sys.exit(0 if lc.kodi_libre(120) else 1)"; }
dmesg_n() { rssh 'dmesg | grep -ciE "soft lockup|vfree\(\)|Internal error" || true' </dev/null; }
controle_cible() { rssh 'grep -q CoreELEC /etc/os-release && hostname' </dev/null >/dev/null || { echo "cible inattendue (pas CoreELEC) : rien fait" >&2; exit 1; }; }

garde() {
  controle_cible
  box_libre || { echo "box occupée (lecture, pause comprise, ou appui depuis moins de 120 s) : rien écrit, relancer plus tard" >&2; exit 3; }
  ( set -o noclobber; echo "versions-kodi pid $$ $(date '+%F %T')" > "$V" ) 2>/dev/null || { echo "KODI-VERROU présent ($(head -c 80 "$V")) : rien écrit" >&2; exit 3; }
  PRIS=1
  box_libre || { echo "box occupée après la prise du verrou : rien écrit" >&2; exit 3; }
  D0=$(dmesg_n); dit "dmesg (soft lockup / vfree / Internal error) avant : $D0"
}
apres() {
  local d; d=$(dmesg_n); dit "dmesg après : $d (avant : $D0)"
  [[ $d -le $D0 ]] || echo "ATTENTION : nouvelles lignes noyau suspectes depuis le début ; voir dmesg sur la box" >&2
}

redemarrer() {  # $1 addonid : désactivé puis réactivé (manifeste et entrées de menu relus), s'il est installé
  rpc Addons.GetAddonDetails "{\"addonid\":\"$1\"}" | grep -q '"result"' || return 0
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$1\",\"enabled\":false}" >/dev/null; sleep 2
  rpc Addons.SetAddonEnabled "{\"addonid\":\"$1\",\"enabled\":true}" >/dev/null; sleep 3
}
journal_kodi() { rssh "grep -a -iE 'ERROR.*(mes\.demandes|stream\.alldebrid|contexte_versions)' /storage/.kodi/temp/kodi.log | tail -5" </dev/null | sed 's/^/  journal Kodi : /' || true; }

# insertions sur une COPIE locale des fichiers de la box (idempotent)
patcher() { python3 -I - "$1" <<'EOF'
import os, re, sys
racine = sys.argv[1]
d = os.path.join(racine, "plugin.video.mes.demandes")
SA = os.path.join(racine, "plugin.video.stream.alldebrid")
MARQ = "pwa-versions-20261222"
BUMP = set()


def remplacer(p, paires, nom):
    if not os.path.exists(p):
        print("%s : absent sur la box : rien à faire" % nom); return False
    s = open(p, encoding="utf-8").read(); n = 0
    for a, b in paires:
        if a in s:
            s = s.replace(a, b); n += 1
    if n:
        compile(s, p, "exec"); open(p, "w", encoding="utf-8").write(s)
    print("%s : %d libellé(s) aligné(s) sur la PWA" % (nom, n) if n else "%s : déjà aligné (ou forme inattendue : non modifié)" % nom)
    return bool(n)


COND = ('[String.IsEqual(ListItem.DBType,movie) | String.IsEqual(ListItem.DBType,episode) | String.IsEqual(ListItem.DBType,season)]'
        ' + !String.IsEmpty(ListItem.DBID) + !String.Contains(System.ProfileName,enfant) + !String.Contains(System.ProfileName,kids)')
p = os.path.join(d, "addon.xml"); s = open(p, encoding="utf-8").read()
if "contexte_versions.py" not in s:
    item = ('      <!-- %s : « Choisir la version » -->\n      <item library="contexte_versions.py">\n        <label>30107</label>\n'
            '        <visible>%s</visible>\n      </item>\n' % (MARQ, COND))
    m = re.search(r'(\n)(\s*<item library="contexte_ameliorer\.py">)', s) or re.search(r'(<menu id="kodi\.core\.main">\n)', s)
    if not m:
        sys.exit("addon.xml : menu contextuel introuvable, rien modifié")
    s = s[:m.end(1)] + item + s[m.end(1):]
    open(p, "w", encoding="utf-8").write(s); print("addon.xml : entrée « Choisir la version » ajoutée"); BUMP.add(d)
else:
    print("addon.xml : déjà posé")
for lang, tr in (("fr_fr", "Choisir la version"), ("en_gb", "Choose version")):
    p = os.path.join(d, "resources/language/resource.language.%s/strings.po" % lang)
    s = open(p, encoding="utf-8").read()
    if '"#30107"' not in s:
        open(p, "w", encoding="utf-8").write(s.rstrip("\n") + '\n\nmsgctxt "#30107"\nmsgid "Choisir la version"\nmsgstr "%s"\n' % tr); print("strings %s : 30107 ajouté" % lang)
p = os.path.join(d, "actions.py")
if os.path.exists(p) and os.path.getsize(p):
    s = open(p, encoding="utf-8").read()
    if "contexte_versions.py" in s:
        print("actions.py : déjà posé")
    elif '    if xbmc.getCondVisibility(COND["garder"]):' in s and "COND = {" in s:
        s = s.replace("COND = {\n", 'COND = {\n    "versions": "%s",   # %s\n' % (COND.replace('"', '\\"'), MARQ), 1)
        s = s.replace('    if xbmc.getCondVisibility(COND["garder"]):', '    if xbmc.getCondVisibility(COND["versions"]):   # %s\n'
                      '        e.append(("Choisir la version", "RunScript(%%scontexte_versions.py)" %% ADDON_DIR))\n'
                      '    if xbmc.getCondVisibility(COND["garder"]):' % MARQ, 1)
        compile(s, p, "exec")
        open(p, "w", encoding="utf-8").write(s); print("actions.py : entrée « Choisir la version » ajoutée au menu d'actions")
    else:
        print("actions.py : menu d'actions de forme inattendue : non modifié (le menu contextuel suffit)")
else:
    print("actions.py : absent sur la box (menu d'actions pas posé) : rien à faire")
ETAT = [('''        return "Au cinéma" if e.startswith("Au cinéma") else e.replace("Pas encore sorti (le ", "Sortie le ").rstrip(")")''',
         '''        # pwa-versions-20261222 : mot de la PWA « À venir » (design-tv L5), date gardée quand elle est connue
        return "À venir · au cinéma" if e.startswith("Au cinéma") else "À venir · " + e.replace("Pas encore sorti (le ", "le ").rstrip(")") if "(le " in e else "À venir"'''),
        ('''    return {"recherche": "Recherche…", "attente": "Attente meilleure version",''',
         '''    # pwa-versions-20261222 : états courts de la PWA (design-tv L5) : « Pas encore trouvé » au lieu de Recherche / Attente meilleure version / Introuvable
    return {"recherche": "Pas encore trouvé", "attente": "Pas encore trouvé",'''),
        ('''"introuvable": "Introuvable pour l'instant"''', '''"introuvable": "Pas encore trouvé"''')]
if remplacer(os.path.join(d, "demandes_etat.py"), ETAT, "demandes_etat.py"):
    BUMP.add(d)
RES = [('''lignes.append("Télécharger dans la médiathèque \\u00b7 meilleure version (4K Dolby Vision \\u00b7 Atmos)"); actions.append("telecharger")''',
        '''lignes.append("Demander \\u00b7 meilleure version (4K Dolby Vision \\u00b7 Atmos)"); actions.append("telecharger")   # pwa-versions-20261222 : mots de la PWA (design-tv L4)'''),
       ('''lignes.append("Surveiller : télécharger dès que la bonne version sort"); actions.append("telecharger")''',
        '''lignes.append("Me prévenir"); actions.append("telecharger")   # pwa-versions-20261222 : mots de la PWA (design-tv L4) ; même action qu'avant'''),
       ('''        court = "Aucune version prête" if raison.lower().startswith("aucune version") else ("Indisponible : " + raison[:48])''',
        '''        court = "Pas encore disponible"   # pwa-versions-20261222 : mots de la PWA (design-tv L4)''')]
if remplacer(os.path.join(SA, "resolve.py"), RES, "stream.alldebrid/resolve.py"):
    BUMP.add(SA)
for x in sorted(BUMP):
    p = os.path.join(x, "addon.xml"); s = open(p, encoding="utf-8").read()
    v = re.search(r'(<addon id="[^"]+"[^>]*?version=")(\d+)\.(\d+)\.(\d+)(")', s)
    s = s[:v.start()] + "%s%s.%s.%d%s" % (v.group(1), v.group(2), v.group(3), int(v.group(4)) + 1, v.group(5)) + s[v.end():]
    open(p, "w", encoding="utf-8").write(s); print("%s : version %s.%s.%d" % (os.path.basename(x), v.group(2), v.group(3), int(v.group(4)) + 1))
EOF
}

recuperer() {   # copie des fichiers actuels de la box dans $1
  mkdir -p "$1"
  rssh "cd $ADR && tar cf - \$(for f in $FICS; do [ -e \$f ] && echo \$f; done)" </dev/null | tar -C "$1" -xf -
}

case $MODE in
--simuler)
  controle_cible
  v=$(rpc Addons.GetAddonDetails '{"addonid":"plugin.video.mes.demandes","properties":["version","enabled"]}' | grep -o '"version": "[0-9.]*"' || true)
  dit "add-on installé : $v"
  lecture_vide && dit "lecture : aucune" || dit "lecture EN COURS : --appliquer refuserait"
  box_libre && dit "box libre (120 s sans appui)" || dit "box PAS libre maintenant : --appliquer refuserait (relancer plus tard ou via kodi-attendre-libre.py)"
  [[ -e $V ]] && dit "KODI-VERROU présent : $(head -c 80 "$V")" || dit "KODI-VERROU libre"
  dit "dmesg (soft lockup / vfree / Internal error) : $(dmesg_n)"
  recuperer "$TMP/avant"; cp -a "$TMP/avant" "$TMP/apres"; patcher "$TMP/apres" | sed 's/^/  /'
  diff -ru "$TMP/avant" "$TMP/apres" | sed 's/^/    /' || true
  journal_kodi
  rssh "[ -e $AD/contexte_versions.py ] && echo '  contexte_versions.py déjà présent sur la box' || echo '  contexte_versions.py serait copié depuis le kit'" </dev/null
  echo "simulation : rien n'a été écrit" ;;
--appliquer)
  garde
  B=/storage/backup-claude-$TS-versions
  rssh "mkdir -p $B && cd $ADR && tar cf $B/avant.tar \$(for f in $FICS $MD/contexte_versions.py; do [ -e \$f ] && echo \$f; done) && echo '  box : sauvegarde $B/avant.tar'" </dev/null
  mkdir -p "$SB/box-$TS"; rssh "cat $B/avant.tar" </dev/null > "$SB/box-$TS/avant.tar"; dit "station : $SB/box-$TS/avant.tar"
  recuperer "$TMP/f"; patcher "$TMP/f" | sed 's/^/  /'
  cp "$KIT/contexte_versions.py" "$TMP/f/$MD/"
  tar -C "$TMP/f" -cf - . | rssh "tar -C $ADR -xf - && chmod -R go-w $AD $ADR/$SA"
  box_libre || echo "  (appui ou lecture pendant la copie : rechargement de l'add-on reporté ; relancer --appliquer, idempotent)" >&2
  if lecture_vide; then
    rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 4' </dev/null
    redemarrer plugin.video.mes.demandes; redemarrer $SA
    dit "add-on rechargé : $(rpc Addons.GetAddonDetails '{"addonid":"plugin.video.mes.demandes","properties":["version","enabled"]}' | grep -o '"version": "[0-9.]*"\|"enabled": [a-z]*' | tr '\n' ' ')"
  fi
  rssh "cd $ADR && python3 -c 'import py_compile,sys; [py_compile.compile(f, doraise=True) for f in sys.argv[1:]]' $MD/contexte_versions.py $MD/actions.py $MD/demandes_etat.py \$( [ -e $SA/resolve.py ] && echo $SA/resolve.py) && echo '  compilation Python sur la box : ok'" </dev/null || echo "  ATTENTION : un fichier ne compile pas sur la box : faire --retour $TS" >&2
  journal_kodi
  apres
  echo "posé ; retour : $0 --retour $TS" ;;
--retour)
  T=$SB/box-$ARG/avant.tar; [[ -s $T ]] || { echo "sauvegarde $T introuvable" >&2; exit 2; }
  garde
  tar tf "$T" | grep -q contexte_versions.py || rssh "rm -f $AD/contexte_versions.py" </dev/null
  rssh "tar -C $ADR -xf -" < "$T"; dit "fichiers d'avant remis"
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null 2>&1; sleep 4' </dev/null
  redemarrer plugin.video.mes.demandes; redemarrer $SA
  apres; echo "retour fait" ;;
esac
