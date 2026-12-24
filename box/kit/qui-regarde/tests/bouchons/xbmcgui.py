# -*- coding: utf-8 -*-
"""Bouchon de xbmcgui : fenêtres et propriétés en mémoire ; WindowXMLDialog joue un SCENARIO (fonction(fenêtre)) à doModal()."""
ACTION_PREVIOUS_MENU, ACTION_NAV_BACK, ACTION_MOVE_UP, ACTION_MOVE_DOWN, ACTION_SELECT_ITEM = 10, 92, 3, 4, 7
NOTIFICATION_INFO, NOTIFICATION_WARNING, NOTIFICATION_ERROR = "info", "warning", "error"
NOTIFICATIONS = []
FENETRES = {}
SCENARIO = {"f": None}
OUVERTES = []


class _Props:
    def __init__(self):
        self.p = {}

    def setProperty(self, k, v):
        self.p[k] = v

    def getProperty(self, k):
        return self.p.get(k, "")

    def clearProperty(self, k):
        self.p.pop(k, None)


class Window(_Props):
    def __new__(cls, wid=10000):
        if wid not in FENETRES:
            o = super().__new__(cls)
            _Props.__init__(o)
            FENETRES[wid] = o
        return FENETRES[wid]

    def __init__(self, wid=10000):
        pass


class ListItem:
    def __init__(self, label=""):
        self.label, self.p = label, {}

    def setProperty(self, k, v):
        self.p[k] = v

    def getProperty(self, k):
        return self.p.get(k, "")

    def getLabel(self):
        return self.label


class Action:
    def __init__(self, i):
        self.i = i

    def getId(self):
        return self.i


class _Controle:
    def __init__(self, cid):
        self.cid, self.pos, self.h = cid, None, None
        self.items, self.sel = [], 0

    def setPosition(self, x, y):
        self.pos = (x, y)

    def setHeight(self, h):
        self.h = h

    def reset(self):
        self.items = []

    def addItems(self, items):
        self.items += list(items)

    def selectItem(self, i):
        self.sel = i

    def getSelectedItem(self):
        return self.items[self.sel] if self.items else None

    def getSelectedPosition(self):
        return self.sel


class WindowXMLDialog(_Props):
    def __init__(self, xml, chemin, skin="default", res="720p"):
        _Props.__init__(self)
        self.xml, self.chemin, self.controles, self.focus, self.ferme = xml, chemin, {}, None, False

    def getControl(self, cid):
        return self.controles.setdefault(cid, _Controle(cid))

    def setFocusId(self, cid):
        self.focus = cid

    def close(self):
        if not self.ferme:
            self.ferme = True
            self.onClose()

    def onClose(self):
        pass

    def doModal(self):
        OUVERTES.append(self)
        self.onInit()
        if SCENARIO["f"]:
            SCENARIO["f"](self)
        if not self.ferme:
            self.close()


class Dialog:
    def notification(self, titre, texte, icone=NOTIFICATION_INFO, ms=5000, son=True):
        NOTIFICATIONS.append((titre, texte))
