"""Mesure de synchronisation d'un .srt contre la parole de la piste audio (bibliothèque ffsubsync de l'image Bazarr).
Ne modifie rien : lit la vidéo et le .srt, affiche un JSON. Lancé dans un conteneur sans réseau, montages en lecture seule.
Corrélation croisée des signaux centrés (parole détectée par webrtc / sous-titre affiché), décalages de -600 à +600 s, trois cadences.
z = hauteur du pic en écarts-types au-dessus de la moyenne des décalages : un vrai calage donne un pic net (z élevé)."""
import json, sys
import numpy as np
from ffsubsync.speech_transformers import VideoSpeechTransformer, make_subtitle_speech_pipeline
SR = 100
video, srt = sys.argv[1], sys.argv[2]
piste = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] else None
ref = np.asarray(VideoSpeechTransformer(vad="webrtc", sample_rate=SR, frame_rate=48000, non_speech_label=0.0, ffmpeg_path="/usr/bin",
                                        ref_stream=piste).fit(video).transform(), dtype=float)
MAXDEC = 600 * SR
out = {"duree_audio": round(len(ref) / SR)}
best = None
ra = ref - ref.mean()
for r in (1.0, 25 / 23.976, 23.976 / 25):
    s = np.asarray(make_subtitle_speech_pipeline(fmt="srt", encoding="infer", scale_factor=r).fit(srt).transform(srt), dtype=float)
    if r == 1.0:
        out["st_s"] = round(s.sum() / SR)
        out["fin_st"] = round(len(s) / SR)
    n = max(len(ref), len(s)) + MAXDEC
    a = np.zeros(n); a[:len(ref)] = ra
    b = np.zeros(n); b[:len(s)] = s - s.mean()
    m = 1 << int(np.ceil(np.log2(2 * n)))
    c = np.fft.irfft(np.fft.rfft(a, m) * np.conj(np.fft.rfft(b, m)), m)   # c[k] = sum a[t+k] b[t]
    dec = np.concatenate([np.arange(0, MAXDEC + 1), np.arange(-MAXDEC, 0)])
    val = np.concatenate([c[:MAXDEC + 1], c[m - MAXDEC:]])
    mu, sd = float(val.mean()), float(val.std()) or 1.0
    i = int(np.argmax(val))
    z = (float(val[i]) - mu) / sd
    if r == 1.0:
        out["z0"] = round((float(c[0]) - mu) / sd, 1)
    out["r%.3f" % r] = [round(z, 1), int(dec[i]) / SR]
    if best is None or z > best[0]:
        best = (z, r, int(dec[i]) / SR)
out["z_best"], out["r_best"], out["dec_best"] = round(best[0], 1), round(best[1], 4), best[2]
print("RESULTAT " + json.dumps(out))
