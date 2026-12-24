# -*- coding: utf-8 -*-
"""Bouchon de xbmcvfs : special:// -> dossier temporaire des essais (RACINE)."""
import os

RACINE = os.environ.get("QR_RACINE", "/tmp/qr-essais")


def translatePath(p):
    for pre in ("special://masterprofile/", "special://profile/"):
        if p.startswith(pre):
            return os.path.join(RACINE, pre.split("//")[1].rstrip("/"), p[len(pre):])
    return p
