"""Carrega project.json do projeto. Procura em $BOOK_PROJECT ou no diretório atual."""
import json, os
P = os.path.abspath(os.environ.get("BOOK_PROJECT", os.getcwd()))
_f = os.path.join(P, "project.json")
if not os.path.exists(_f):
    raise SystemExit(f"project.json não encontrado em {P} (defina BOOK_PROJECT ou rode a partir da pasta do projeto)")
C = json.load(open(_f, encoding="utf-8"))
def path(k, default=None):
    v = C.get(k, default)
    return v if v is None or os.path.isabs(v) else os.path.join(P, v)
SRC = path("source_pdf")
W = P
DATA = os.path.join(P, "data")
TRANS = os.path.join(P, "trans")
SOURCE = os.path.join(P, "source")
FD = path("fonts_dir", "fonts").rstrip("/") + "/"
FAMILIES = tuple(C.get("families", []))
FONTMAP = [tuple(x) for x in C.get("fontmap", [])]
DEFAULT_FONT = C.get("default_font")
SMALLCAPS = set(C.get("smallcaps", []))
SMALLCAPS_FONTS = tuple(C.get("smallcaps_fonts", []))
BULLET_KEY = C.get("bullet_key")
KEEP = tuple(C.get("keep_fonts", []))
LANG = C.get("hyphen_lang", "pt_BR")
MARGIN = C.get("side_margin", 45)
BOTTOM = C.get("bottom_margin", 55)
TEXT_STROKE = C.get("text_stroke", {})
GUTTERS = C.get("column_gutters")

def key_is_smallcaps(k):
    if k in SMALLCAPS:
        return True
    font = k.split("|", 1)[0]
    return any(font == p or font.startswith(p) for p in SMALLCAPS_FONTS)
