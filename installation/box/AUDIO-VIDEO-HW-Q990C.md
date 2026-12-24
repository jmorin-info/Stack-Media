# Son et image avec la barre Samsung HW-Q990C : sources, choix du kit, incertitudes

Recherche du 23/12/2026, faite sur le web sans aucun appareil. Le téléviseur du foyer n'est **pas encore connu**.

Niveaux de confiance :
- **V** : vérifié dans la source ;
- **D** : déduit ;
- **NT** : non trouvé.

## 1. Formats que la barre décode

| Format | Statut | Source |
|---|---|---|
| Dolby Atmos, Dolby TrueHD, Dolby Digital Plus, Dolby MAT | décodés (V) | fiche Samsung AU HW-Q990C/XY (PDF du 27/02/2023) : https://images.samsung.com/is/content/samsung/assets/au/tvs/product-specs/SamsungQ990CSoundbar2023Specifications-1.pdf ; pages Samsung CA et ZA |
| DTS:X, DTS-HD MA, DTS-HD HRA, DTS 5.1 | décodés (V) | fiche Samsung « MODEL: HW-Q990C/ZA » (10/02/2023) : https://images.salsify.com/image/upload/s--BT0rWJfB--/eoslz012nysv50fce6dr.pdf |
| PCM multicanal | « Multi channel » (V) ; nombre de canaux et fréquences : NT | fiches Samsung |
| Atmos et DTS:X par l'**entrée HDMI IN** | oui : la source doit sortir en bitstream, l'écran de la barre affiche « DOLBY ATMOS » ou « DTS:X » (V) | manuel, p. 19 : https://www.manualslib.com/manual/3041821/Samsung-Hw-Q990c.html |
| Par l'**eARC** | la norme transporte TrueHD, Atmos, DTS-HD et DTS:X (V) ; pour la Q990C, D. **Dépend du téléviseur** : beaucoup ne relaient pas le DTS-HD / DTS:X | https://www.samsung.com/us/support/answer/ANS10006962/ |
| Par l'ARC simple | ni TrueHD ni DTS-HD : formats compressés seulement (V pour la norme) | même page |

## 2. Entrées HDMI et image

- 2 entrées HDMI IN, 1 sortie HDMI eARC, 1 entrée optique (V, fiches Samsung).
- « 4K Video Pass » et « HDR10+ » (V). **Le Dolby Vision n'apparaît dans aucune fiche Samsung** (V).
- Pas de 4K 120 Hz ni de VRR (V : Expert Reviews, 28/11/2023, https://www.expertreviews.co.uk/technology/tvs-home-cinema/samsung-hw-q990c-review ; extrait Rtings). ALLM présent.
- En 4K à 60 Hz : RGB et 4:4:4 en 8 bits seulement ; 4:2:2 et 4:2:0 en 8, 10 et 12 bits (V avec réserve : tableau du manuel, édition chinoise, p. 75). Cela correspond à du HDMI 2.0 (D).
- Dolby Vision à travers la barre :
  - la presse l'annonce (Expert Reviews ; extrait TechRadar) ;
  - **un utilisateur AM6B+ → Q990C → Sony A95L n'en avait pas** ; il l'a retrouvé en branchant la box sur le téléviseur (V, 17-18/05/2025 : https://discourse.coreelec.org/t/am6b-no-dolby-vision-through-samsung-soundbar-q990c/55343).
- Cas voisins :
  - AM6B+ → Q990D → LG C2 : audio limité au Dolby Digital parce que l'option TrueHD de Kodi n'apparaît qu'en mode de réglages « Avancé » (https://discourse.coreelec.org/t/no-lossless-audio-ugoos-am6b-samsung-q990d/53423). **Le kit pose ce réglage directement** ;
  - bug de lecture de l'EDID corrigé dans CoreELEC en 2024 (https://discourse.coreelec.org/t/ugoos-am6b-dolby-vision-not-working-when-soundbar-earc-plugged-into-tv/51649).
- Silence d'environ 1 s au changement de format : jugé normal par Samsung (https://community.samsung.com/us/conversations/Home-Theater/Soundbar-silent-for-a-second-after-input-audio-format-changes/us_2742387). Le kit met 2 s de pause au changement de fréquence d'image.

## 3. Ce que fait le kit pour chaque branchement (questionnaire, `SON_BRANCHEMENT`)

| Réponse | Branchement | Réglages Kodi / CoreELEC posés |
|---|---|---|
| `tv-earc` | box → TV ; TV (eARC) → barre | sortie HDMI ; 7.1 ; passthrough AC3, E-AC3, DTS ; TrueHD et DTS-HD **si l'EDID vu par la box les annonce** (sinon décodés par la box en PCM multicanal) ; pas de transcodage AC3 |
| `barre-hdmi` | box → HDMI IN de la barre → TV | 7.1 ; passthrough de tout (AC3, E-AC3, DTS, TrueHD, DTS-HD) ; avertissement si le téléviseur est Dolby Vision (à vérifier à l'œil) |
| `tv-arc` | box → TV ; TV (ARC) → barre | 5.1 ; passthrough AC3, E-AC3, DTS ; TrueHD et DTS-HD coupés ; pistes sans perte décodées puis réencodées en Dolby Digital |
| `tv-seule` | haut-parleurs du téléviseur | stéréo, pas de passthrough |

Image :
- 2160p 60 Hz pour l'interface ;
- liste blanche de 16 modes (2160p et 1080p × 23,976 / 24 / 25 / 29,97 / 30 / 50 / 59,94 / 60) ;
- cadence d'origine des films ;
- Dolby Vision en « TV-led » seulement si le téléviseur l'annonce.
- **Jamais** de charge VSVDB ni de luminance propres à un autre téléviseur.

## 4. Ce que le questionnaire demande (et propose)

1. Téléviseur 4K ? Proposé d'après les modes annoncés par l'écran (EDID).
2. HDR : Dolby Vision, HDR10+, HDR10 ou aucun ? Proposé d'après `dv_cap` et `hdr_cap`.
3. Branchement du son (voir tableau). Proposé : `tv-earc`, le choix le plus sûr pour l'image.
   - Si l'EDID annonce TrueHD et DTS-HD, la barre est bien vue par la box.
   - Si seul TrueHD est annoncé, le téléviseur ne relaie pas le DTS sans perte.
4. Télécommande, réseau, veille avec le téléviseur, profil Enfants, langues.

## 5. Ce qui reste incertain tant que le téléviseur n'est pas connu

1. Passage du **Dolby Vision** à travers la barre : non confirmé par Samsung, contredit par un utilisateur AM6B+. **À vérifier à l'œil** (LISEZMOI, étape 6).
2. Relais du **DTS-HD / DTS:X** par le téléviseur en eARC : dépend de la marque et du modèle.
3. Aucun tableau officiel Samsung des formats par entrée (HDMI IN, eARC, ARC, optique), ni des fréquences du PCM multicanal.
4. Version actuelle du logiciel de la barre : NT. Une version 1010.5 de fin 2024 a fait l'objet de plaintes sur le rendu sonore, sur le forum Samsung UE (lu seulement en extrait).
5. Les pages de test de Rtings n'ont pas pu être lues : connexion obligatoire.
