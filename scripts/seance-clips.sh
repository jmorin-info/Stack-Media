#!/usr/bin/env bash
# seance-clips.sh : cartons maison de la « Séance de la semaine » (refaits le 19/12/2026 après l'avis de jmorin sur le son de « Prochainement »).
# Dossier /srv/media/library/seance/clips/ (smb://10.0.0.10/media/seance/clips/, HORS sources Kodi : aucune fiche, aucun scan).
# Style maison ORIGINAL (aucun logo, jingle ni visuel d'une chaîne de cinéma) : vrai noir (OLED), typographie serif fine sur un filet doré
# fin, fondus au noir de 1,2 s à l'entrée et à la sortie, 5 à 6 s ; 3840x2160 23,976 i/s SDR BT.709, HEVC 10 bits
# CRF 8 (sans bandes de dégradé) ; audio E-AC3 5.1 640 kbit/s à faible niveau, en TROIS variantes :
#   muette  : silence numérique 5.1 (la barre de son reste en Dolby Digital Plus, aucun bruit)      <- variante par défaut
#   nappe   : accord tenu très doux (la, mi, do#) qui gonfle puis s'éteint, vers -30 dBFS
#   souffle : souffle grave filtré très doux, grave à peine perceptible sur le caisson
# Fichiers : ouverture-<variante>.mkv (« Prochainement »), annonce-<variante>.mkv (« Votre film va commencer · Bonne séance ») ;
# ouverture.mkv, annonce.mkv et intro-neutre.mkv sont des LIENS vers la variante choisie (intro-neutre = annonce : carton joué avant un
# film sans intro Dolby/DTS). Un vrai fichier ouverture/annonce/intro-neutre déposé par jmorin n'est jamais remplacé.
#   --simuler | --appliquer [--variante muette|nappe|souffle] | --variante <v> (change seulement les liens) | --retour (retire les cartons maison)
set -euo pipefail
PILE=/srv/media-stack; CLIPS=/srv/media/library/seance/clips; IMAGE=media-trailers:actuel
SERIF=/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc; SANS=/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf
MODE=${1:-}; VAR=muette
[[ ${2:-} == --variante ]] && VAR=${3:-}; [[ $MODE == --variante ]] && VAR=${2:-}
[[ $MODE =~ ^--(simuler|appliquer|retour|variante)$ && $VAR =~ ^(muette|nappe|souffle)$ ]] || { echo "usage : $0 --simuler | --appliquer [--variante muette|nappe|souffle] | --variante <v> | --retour" >&2; exit 2; }
mountpoint -q /srv/media/library || { echo "ERREUR : pool non monté" >&2; exit 1; }
CARTONS=(ouverture annonce); VARIANTES=(muette nappe souffle)

lier() {   # liens ouverture.mkv / annonce.mkv / intro-neutre.mkv -> variante, sans toucher un vrai fichier de jmorin
  local n cible
  for n in ouverture annonce intro-neutre; do
    cible=$([[ $n == intro-neutre ]] && echo annonce || echo $n)-$VAR.mkv
    [[ -e $CLIPS/$cible ]] || { echo "absent : $cible"; continue; }
    if [[ -e $CLIPS/$n.mkv && ! -L $CLIPS/$n.mkv ]]; then
      if [[ -f $CLIPS/.maison-$n.sha256 ]] && (cd "$CLIPS" && sha256sum -c --status ".maison-$n.sha256") 2>/dev/null; then rm -f "$CLIPS/$n.mkv" "$CLIPS/.maison-$n.sha256"
      else echo "conservé (fichier de jmorin) : $n.mkv"; continue; fi
    fi
    ln -sfn "$cible" "$CLIPS/$n.mkv"; chown -h media:media "$CLIPS/$n.mkv"; echo "lien : $n.mkv -> $cible"
  done
}

if [[ $MODE == --retour ]]; then
  for n in ouverture annonce intro-neutre; do [[ -L $CLIPS/$n.mkv ]] && rm -f "$CLIPS/$n.mkv" && echo "lien retiré : $n.mkv"; done
  for c in "${CARTONS[@]}"; do for v in "${VARIANTES[@]}"; do rm -f "$CLIPS/$c-$v.mkv" && echo "retiré : $c-$v.mkv"; done; done
  exit 0
fi
if [[ $MODE == --variante ]]; then lier; exit 0; fi
if [[ $MODE == --simuler ]]; then echo "à fabriquer : ${CARTONS[*]} x ${VARIANTES[*]} dans $CLIPS ; liens vers « $VAR » (rien n'est écrit)"; exit 0; fi
install -d -o media -g media -m 755 "$CLIPS"
DR="docker run --rm --network none --user 985:966 --read-only --cap-drop ALL --cap-add SYS_NICE --security-opt no-new-privileges --memory 6g --cpus 8 --cpu-shares 128 --tmpfs /tmp:size=64m"
TMP=$(mktemp -d /srv/media/library/seance/clips/.fab.XXXXXX); chown media:media "$TMP"; trap 'rm -rf "$TMP"' EXIT

image() {   # nom durée « titre » « surtitre » -> $TMP/<nom>.video.mkv (sans son)
  local nom=$1 d=$2 t=$3 s=$4
  local fin; fin=$(echo "$d - 1.2" | bc)
  local fade="if(lt(t\,1.2)\,t/1.2\,if(gt(t\,$fin)\,($d-t)/1.2\,1))"
  local vf="drawtext=fontfile=/serif.ttc:text='$t':fontcolor=0xE9E2D2:fontsize=168:x=(w-text_w)/2:y=(h-text_h)/2-40-6*t:alpha='0.92*$fade'"
  [[ -n $s ]] && vf+=",drawtext=fontfile=/sans.ttf:text='$s':fontcolor=0x8F887C:fontsize=44:x=(w-text_w)/2:y=(h/2)-230-6*t:alpha='0.85*$fade'"
  vf+=",drawbox=x=(iw-720)/2:y=(ih/2)+96:w=720:h=3:color=0x9C8657@0.85:t=fill"
  vf+=",fade=t=in:st=0:d=1.2,fade=t=out:st=$fin:d=1.2,format=yuv420p10le"
  $DR -v "$TMP:/o" -v "$SERIF:/serif.ttc:ro" -v "$SANS:/sans.ttf:ro" "$IMAGE" nice -n 19 ffmpeg -hide_banner -loglevel error -y \
    -f lavfi -i "color=c=black:s=3840x2160:r=24000/1001:d=$d" -vf "$vf" \
    -c:v libx265 -preset slow -crf 8 -x265-params "log-level=error:pools=8:aq-mode=3:colorprim=bt709:transfer=bt709:colormatrix=bt709:range=limited" \
    -color_primaries bt709 -color_trc bt709 -colorspace bt709 -tag:v hvc1 -an "/o/$nom.video.mkv" 2>&1 | grep -v set_mempolicy || true
  [[ -s $TMP/$nom.video.mkv ]] || { echo "ERREUR : image $nom" >&2; exit 1; }
}

son() {   # variante durée -> source lavfi 5.1
  local v=$1 d=$2 env="min(1\,t/1.6)*min(1\,($2-t)/1.6)"
  case $v in
    muette)  echo "anullsrc=r=48000:cl=5.1(side):d=$d" ;;
    nappe)   local a="(0.018*sin(2*PI*110*t)+0.014*sin(2*PI*164.81*t)+0.010*sin(2*PI*220.6*t)+0.006*sin(2*PI*277.18*t))*$env"
             echo "aevalsrc=$a|$a|0.6*($a)|0.012*sin(2*PI*55*t)*$env|0.8*($a)|0.8*($a):s=48000:d=$d:c=5.1(side),lowpass=f=1400" ;;
    souffle) echo "anoisesrc=color=brown:amplitude=0.05:r=48000:d=$d,lowpass=f=500,volume='$env':eval=frame,pan=5.1(side)|FL=0.6*c0|FR=0.6*c0|FC=0.2*c0|LFE=0.15*c0|SL=0.5*c0|SR=0.5*c0" ;;
  esac
}

for c in "${CARTONS[@]}"; do
  case $c in ouverture) d=5; t="Prochainement"; s="" ;; annonce) d=6; t="Bonne séance"; s="V O T R E   F I L M   V A   C O M M E N C E R" ;; esac
  image "$c" "$d" "$t" "$s"
  for v in "${VARIANTES[@]}"; do
    $DR -v "$TMP:/o" "$IMAGE" ffmpeg -hide_banner -loglevel error -y -i "/o/$c.video.mkv" -f lavfi -i "$(son "$v" "$d")" \
      -map 0:v -map 1:a -c:v copy -c:a eac3 -b:a 640k -metadata:s:a:0 language=fra -metadata title="$t" -shortest "/o/$c-$v.mkv"
    install -o media -g media -m 644 "$TMP/$c-$v.mkv" "$CLIPS/$c-$v.mkv"
    echo "fabriqué : $c-$v.mkv"
  done
done
lier
