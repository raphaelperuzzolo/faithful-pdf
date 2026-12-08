"""Aplica as traduções (trans/pNNN.txt) sobre as páginas originais, refluindo o texto
nas linhas originais (vagas). Uso: render.py PRIMEIRA ULTIMA SAIDA.pdf"""
import sys, json, os, re, glob, statistics
from collections import Counter
import pymupdf, pyphen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import SRC, W, FD, FAMILIES, FONTMAP, DEFAULT_FONT, SMALLCAPS, BULLET_KEY, LANG, MARGIN, BOTTOM, key_is_smallcaps
import inline_art
import flow_bands
SC_FAKE = 0.8
styles = json.load(open(W + "/data/styles.json", encoding="utf-8"))
rev = {v: k for k, v in styles.items()}
dic = pyphen.Pyphen(lang=LANG)
TERM = tuple(".!?:…”\"’)")
_fc = {}
def font_for(key):
    f = key.split("|")[0]
    for pre, file in FONTMAP:
        if f.startswith(pre):
            break
    else:
        file = DEFAULT_FONT
    if file not in _fc:
        _fc[file] = pymupdf.Font(fontfile=FD + file)
    return _fc[file]

def kparts(key):
    f, z, c = key.split("|")
    c = int(c, 16)
    return float(z), ((c >> 16) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)

def fam(f):
    for p in FAMILIES:
        if f.startswith(p): return p
    return f
def same_family(k1, k2):
    f1, z1, c1 = k1.split("|"); f2, z2, c2 = k2.split("|")
    return fam(f1) == fam(f2) and c1 == c2 and abs(float(z1) - float(z2)) < 0.6

def page_centered(lines, page_w):
    """Título/citação centrados na página (não prosa de coluna).

    Em títulos Aniron de 2 linhas a 1ª costuma ficar ~8–14 pt fora do meio e a
    2ª no eixo. Títulos largos (ex. "wilderland character lifepaths") têm
    margens simétricas — mas a prosa da intro também (bloco centrado na página);
    só aplique a regra de margens a tipografia de título (≥12 pt, poucas linhas).
    """
    if not lines or page_w <= 0:
        return False
    x0 = min(l["x0"] for l in lines)
    x1 = max(l["x1"] for l in lines)
    mid = page_w / 2
    ocx = (x0 + x1) / 2
    sizes = [l.get("size") or 0 for l in lines]
    title_like = max(sizes) >= 12 and len(lines) <= 3
    if title_like and abs(ocx - mid) <= 8 and abs(x0 - (page_w - x1)) <= 16:
        return True
    if x1 - x0 > page_w * 0.72:
        return False
    if abs(ocx - mid) <= 10 and (title_like or len(lines) == 1):
        return True
    if title_like and any(abs((l["x0"] + l["x1"]) / 2 - mid) <= 3.5 for l in lines) and abs(ocx - mid) <= 20:
        return True
    return False

def _cluster_vals(vals, gap=22):
    vals = sorted(vals)
    clusters = []
    for x in vals:
        if not clusters or x - clusters[-1][0] > gap:
            clusters.append([x])
        else:
            clusters[-1].append(x)
    return clusters

def _column_left_clusters(units):
    lefts = []
    for v in units:
        if len(v.get("lines") or []) < 2:
            continue
        if max(l.get("size") or 0 for l in v["lines"]) >= 14:
            continue
        lefts.append(min(l["x0"] for l in v["lines"]))
    return [statistics.median(c) for c in _cluster_vals(lefts) if len(c) >= 2]

def _column_right(units, cleft, page_w):
    rights = []
    for v in units:
        if max((l.get("size") or 0) for l in (v.get("lines") or []) or [0]) >= 14:
            continue
        if not v.get("lines"):
            continue
        vx0 = min(l["x0"] for l in v["lines"])
        if not (cleft - 5 <= vx0 <= cleft + 48):
            continue
        rights.extend(l["x1"] for l in v["lines"] if (l["x1"] - l["x0"]) > 70)
    if not rights:
        return None
    cands = []
    for c in _cluster_vals(rights, gap=28):
        m = statistics.median(c)
        width = m - cleft
        if 90 <= width <= 280:
            cands.append((len(c), m))
    if cands:
        return min(max(cands)[1], page_w - MARGIN)
    m = statistics.median(rights)
    return m if 90 <= m - cleft <= 320 else None

def column_center_axis(u, units, page_w):
    """Eixo se o título/rótulo estiver centrado na coluna (margens laterais parecidas)."""
    if not u.get("lines") or len(u["lines"]) > 3:
        return None
    if u.get("bullet") or leader_unit(u):
        return None
    size = max(l.get("size") or 0 for l in u["lines"])
    display = size >= 14 or u["key"].startswith(("Apothecary", "Zallman"))
    x0 = min(l["x0"] for l in u["lines"])
    x1 = max(l["x1"] for l in u["lines"])
    ocx = (x0 + x1) / 2
    w = x1 - x0
    if dual_band_headers(u):
        return None
    if abs(ocx - page_w / 2) <= 10 and w < page_w * 0.72:
        return page_w / 2
    cols = _column_left_clusters(units)
    best = None
    for cleft in cols:
        if cleft > x0 + 8:
            continue
        cright = _column_right(units, cleft, page_w)
        if cright is None or cright - cleft < 90:
            continue
        cmid = (cleft + cright) / 2
        left_pad, right_pad = x0 - cleft, cright - x1
        if left_pad <= 6:
            continue
        tol = 20 if display else 14
        if abs(ocx - cmid) <= tol and w < (cright - cleft) * 0.92 and (right_pad > 2 or display):
            # Eixo = meio do texto EN (estável); cmid só orienta a coluna.
            axis = ocx if display else cmid
            score = -abs(ocx - cmid)
            if best is None or score > best[0]:
                best = (score, axis)
            continue
        if right_pad > 6 and abs(left_pad - right_pad) <= 24:
            score = -abs(left_pad - right_pad)
            if best is None or score > best[0]:
                best = (score, ocx if display else cmid)
    if best:
        return best[1]
    if display:
        peers = []
        for v in units:
            if v is u or len(v.get("lines") or []) > 2:
                continue
            if max(l.get("size") or 0 for l in v["lines"]) < 14:
                continue
            vcx = (min(l["x0"] for l in v["lines"]) + max(l["x1"] for l in v["lines"])) / 2
            if abs(vcx - ocx) <= 3:
                peers.append(vcx)
        if peers:
            return statistics.median(peers + [ocx])
    return None

def split_units(units, trans, page_w=None):
    """unidades com chaves uid#n na tradução são divididas em uma unidade por linha"""
    out = []
    for u in units:
        if any(k.startswith(u["uid"] + "#") for k in trans):
            parent_center = (u.get("align") == "center"
                             or (page_w is not None and page_centered(u["lines"], page_w))
                             or (page_w is not None and column_center_axis(u, units, page_w) is not None))
            for n, l in enumerate(u["lines"]):
                v = dict(u); v["lines"] = [l]; v["uid"] = f'{u["uid"]}#{n}'
                v["bullet"] = u["bullet"] and n == 0
                v["text"] = l.get("raw", "")
                if parent_center:
                    v["align"] = "center"
                out.append(v)
        else:
            out.append(u)
    return out

def load_trans(pno):
    f = f"{W}/trans/p{pno:03d}.txt"
    t = {}
    if os.path.exists(f):
        with open(f, encoding="utf-8") as source:
            for line in source:
                m = re.match(r"\s*(p\d{3}u\d{3}(?:#\d+)?):\s?(.*)$", line.rstrip("\n"))
                if m: t[m.group(1)] = scrub_controls(m.group(2).strip())
    return t

# ---------- texto -> palavras com estilo ----------
def scrub_controls(text):
    """Remove controles C0 do PDF (\x03 etc.) que não têm glifo e geram tofu no editor."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r'<s k="s\d+"></s>', "", text)
    return text

def runs(text, base):
    out = []
    pos = 0
    text = scrub_controls(text)
    for m in re.finditer(r'<s k="(s\d+)">(.*?)</s>', text):
        if m.start() > pos: out.append((text[pos:m.start()], base))
        out.append((m.group(2), rev.get(m.group(1), base)))
        pos = m.end()
    if pos < len(text): out.append((text[pos:], base))
    return out

def span_smallcaps(k, unit_sc=False):
    return unit_sc or key_is_smallcaps(k)

def is_letterspaced_text(text):
    plain = scrub_controls(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", text or "")).strip()
    parts = plain.split()
    if len(parts) < 3:
        return False
    short = sum(1 for x in parts if len(re.sub(r"\W", "", x)) <= 2)
    return short / len(parts) >= 0.6

def words(text, base, caps=False):
    """Tokeniza. Retorna (ws, gaps) onde gaps[i] precede ws[i+1]: 'letter' ou 'word'."""
    ws, gaps, cur = [], [], []
    pending_gap = None
    def flush():
        nonlocal cur, pending_gap
        if not cur:
            return
        if ws:
            gaps.append(pending_gap or "letter")
        ws.append(cur)
        cur = []
        pending_gap = None
    for t, k in runs(text, base):
        parts = re.split(rf"( +|{inline_art.MARKER.pattern})", t)
        for p in parts:
            if p is None or p == "":
                continue
            if p[0] == " " and not p.strip():
                flush()
                kind = "word" if len(p) >= 2 else "letter"
                if pending_gap == "word" or kind == "word":
                    pending_gap = "word"
                else:
                    pending_gap = "letter"
            else:
                sc = span_smallcaps(k, caps)
                cur.append([p.upper() if sc and not inline_art.MARKER.fullmatch(p) else p, k])
    flush()
    return ws, gaps

class Meas:
    def __init__(self, scale, tracking=0.0, smallcaps=False, icons=None, letter_space=None, word_space=None):
        self.s = scale; self.tr = tracking; self.sc = smallcaps
        self.icons = icons or {}
        self.letter_space = letter_space
        self.word_space = word_space
    def piece_sc(self, k):
        return span_smallcaps(k, self.sc)
    def piece_w(self, t, k):
        if t in self.icons:
            box = self.icons[t]["bbox"]
            return box[2] - box[0] + 2 * inline_art.PAD
        z, _ = kparts(k)
        f = font_for(k)
        ntr = max(0, len(t) - 1)
        if self.piece_sc(k):
            zz = z * self.s * SC_FAKE
            return sum(f.text_length(ch, zz) for ch in t) + self.tr * ntr
        return f.text_length(t, z * self.s) + self.tr * ntr
    def word_w(self, w):
        return sum(self.piece_w(t, k) for t, k in w)
    def space_w(self, k):
        return self.gap_w(k, "letter")
    def gap_w(self, k, kind="letter"):
        if kind == "word" and self.word_space is not None:
            return self.word_space * self.s
        if self.letter_space is not None:
            return self.letter_space * self.s
        z, _ = kparts(k)
        return self.tr + font_for(k).text_length(" ", z * self.s) + self.tr

LEADER_RE = re.compile(r"^(.*?)([.\u00B7\u2022\u2024\u2219\u2026]{2,}\s*|\.\s+)(\d+)\s*$")

def plain_unit_text(u):
    raw = u.get("pt") if u.get("pt") is not None else (u.get("text") or "")
    return scrub_controls(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", raw))

def leader_parts(text):
    plain = scrub_controls(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", text or "")).rstrip()
    m = LEADER_RE.match(plain)
    if not m:
        return None
    title = m.group(1).rstrip()
    if not title:
        return None
    return title, m.group(3)

def leader_unit(u):
    plain = plain_unit_text(u)
    if plain.count(".") >= 4:
        return True
    if leader_parts(plain):
        return True
    if (len(u.get("lines", [])) == 1 and "Caslon" in (u.get("key") or "")
            and re.search(r"\d+\s*$", plain) and "." in plain):
        return True
    return False

def line_widths(u):
    return [l["x1"] - l["x0"] for l in u.get("lines") or []]

def body_widths(ws):
    if not ws:
        return ws
    if len(ws) >= 2 and ws[-1] < 0.75 * max(ws):
        return ws[:-1]
    return ws

def irregular_widths(u):
    body = body_widths(line_widths(u))
    return len(body) >= 2 and max(body) - min(body) > 24

def irregular_lefts(u):
    lefts = [l["x0"] for l in u.get("lines") or []]
    return len(lefts) >= 2 and max(lefts) - min(lefts) > 8

def dual_band_headers(u):
    """Duas faixas/colunas no mesmo uid (ex. PLAYER OPTIONS | APPENDICES)."""
    lefts = [l["x0"] for l in u.get("lines") or []]
    return len(lefts) >= 2 and max(lefts) - min(lefts) > 80

def shaped_block(u):
    """Bloco com contorno (capitular, arte): vagas por linha, não recentralizar."""
    if dual_band_headers(u):
        return False
    return irregular_widths(u) or irregular_lefts(u)

def hyph_split(word, meas, avail):
    """tenta quebrar a palavra (lista de pedaços) com hífen para caber em avail"""
    txt = "".join(t for t, k in word)
    core = re.match(r"^([^\wÀ-ÿ]*)([\wÀ-ÿ]+)(.*)$", txt)
    if not core or len(core.group(2)) < 6 or len(word) != 1: return None
    k = word[0][1]
    best = None
    for a, b in dic.iterate(core.group(2)):
        left = core.group(1) + a + "-"
        right = b + core.group(3)
        if len(a) < 3 or len(b) < 3: continue
        if meas.piece_w(left, k) <= avail:
            if best is None or len(left) > len(best[0]): best = (left, right)
    if best: return [[best[0], k]], [[best[1], k]]
    return None

# ---------- geometria das vagas ----------
def build_slots(units, page_w):
    slots = []
    for ui, u in enumerate(units):
        L = u["lines"]
        if u["bullet"]:
            hang = L[0]["tx0"] - L[0]["x0"]
            for j, l in enumerate(L):
                left = L[0]["x0"] if j == 0 else l["x0"] - hang
                slots.append({"u": ui, "left": left, "right": l["x1"], "base": l["base"], "full": False})
        else:
            if len(L) >= 2 and abs(L[1]["base"] - L[0]["base"]) < 3 * L[0]["size"] and L[0]["x0"] > L[1]["x0"] + 3 and L[0]["x0"] - L[1]["x0"] < 40:
                left0 = L[1]["x0"]
            else:
                left0 = L[0]["x0"]
            for j, l in enumerate(L):
                slots.append({"u": ui, "left": left0 if j == 0 else l["x0"], "right": l["x1"], "base": l["base"], "full": False})
        u["indent"] = 0 if u["bullet"] else round(L[0]["x0"] - slots[-len(L)]["left"], 2)
        u["hang"] = round(L[0]["tx0"] - L[0]["x0"], 2) if u["bullet"] else 0
    for ui, u in enumerate(units):
        if leader_unit(u) or irregular_widths(u):
            continue
        mine = [s for s in slots if s["u"] == ui]
        if len(mine) < 2:
            continue
        wide = max(s["right"] for s in mine)
        for s in mine:
            s["right"] = wide
    for i, s in enumerate(slots):
        u = units[s["u"]]
        if leader_unit(u) or irregular_widths(u):
            continue
        near = [t for t in slots[max(0, i - 8): i + 9]
                if t is not s and not irregular_widths(units[t["u"]])
                and same_family(units[t["u"]]["key"], u["key"])
                and -20 <= s["left"] - t["left"] <= 20
                and abs(t["base"] - s["base"]) < 90 and t["right"] > s["left"]]
        if len(near) < 2:
            continue
        near_rights = [t["right"] for t in near]
        if max(near_rights) - min(near_rights) > 24:
            continue
        s["right"] = max(near_rights + [s["right"]])
    allL = [(l, v) for v in units for l in v["lines"]]
    for ui, u in enumerate(units):
        if u["align"] == "justify" or leader_unit(u):
            continue
        _left = min(l["x0"] for l in u["lines"])
        _max_w = max(l["x1"] - l["x0"] for l in u["lines"])
        _short = [l for l in u["lines"] if (l["x1"] - l["x0"]) < 0.75 * _max_w]
        _short_flush = bool(_short) and all(abs(l["x0"] - _left) < 3 for l in _short)
        _short_centered = bool(_short) and all(l["x0"] > _left + 8 for l in _short)
        _near_left = all(l["x0"] <= _left + 15 for l in u["lines"])
        _display = max(l.get("size") or 0 for l in u["lines"]) >= 18
        same_left = (len(u["lines"]) > 1 and not _display and not _short_centered and
                     (_short_flush or _near_left))
        col_axis = column_center_axis(u, units, page_w)
        wants_center = (u["align"] == "center" or page_centered(u["lines"], page_w)
                        or col_axis is not None)
        if wants_center and shaped_block(u):
            fullish = sum(1 for l in u["lines"] if (l["x1"] - l["x0"]) > 0.82 * max(
                m["x1"] - m["x0"] for m in u["lines"])) >= max(1, len(u["lines"]) - 2)
            u["align"] = "justify" if fullish else "left"
            continue
        if wants_center and dual_band_headers(u):
            u["align"] = "center"
            for l in u["lines"]:
                s = next(t for t in slots if t["u"] == ui and abs(t["base"] - l["base"]) < 0.15)
                cx = (l["x0"] + l["x1"]) / 2
                w = l["x1"] - l["x0"]
                half = max(w * 0.9, 0.5 * w + 36)
                s["left"] = max(MARGIN, cx - half)
                s["right"] = min(page_w - MARGIN, cx + half)
            continue
        if wants_center and (col_axis is not None or not same_left):
            u["align"] = "center"
            for l in u["lines"]:
                s = next(t for t in slots if t["u"] == ui and abs(t["base"] - l["base"]) < 0.15)
                cx = (l["x0"] + l["x1"]) / 2
                if col_axis is not None:
                    axis = col_axis
                else:
                    axis = cx
                w = l["x1"] - l["x0"]
                room = min(axis - MARGIN, page_w - MARGIN - axis)
                if _display and len(u["lines"]) > 1:
                    half = min(room, w * 0.5 + 2)
                else:
                    half = min(room, max(w * 0.85, 0.5 * w + 50, w + 36))
                s["left"] = axis - half
                s["right"] = axis + half
            continue
        if same_left and u["align"] == "center":
            u["align"] = "left"
        if len(u["lines"]) != 1:
            continue
        l = u["lines"][0]
        s = next(t for t in slots if t["u"] == ui)
        near = [m["x1"] for m, v in allL if v is not u and abs(m["base"] - l["base"]) < 70 and abs(m["x0"] - l["x0"]) < 25]
        w = l["x1"] - l["x0"]
        lim = max(near) if near else l["x1"] + 0.5 * w
        lim = min(lim, page_w - 30)
        cx = (l["x0"] + l["x1"]) / 2
        mates = [m for m, v in allL if v is not u and abs(m["base"] - l["base"]) < 1.5]
        dmin = min([abs(cx - (m["x0"] + m["x1"]) / 2) for m in mates] or [1e9])
        if mates and dmin >= 90 and all(m["x1"] - m["x0"] < 30 for m in mates):
            right_m = [m["x0"] for m in mates if m["x0"] > l["x1"]]
            s["right"] = min(max(s["right"], lim), (min(right_m) - 6) if right_m else 1e9)
            continue
        if mates and dmin < 85:
            u["align"] = "left"
            right_m = [m["x0"] for m in mates if m["x0"] > l["x0"] + 2]
            if right_m:
                cap = min(right_m) - 1
            else:
                col_end = 308 if l["x0"] < 300 else page_w - MARGIN
                cap = max(s["right"], lim, l["x0"] + max(w * 1.8, 52), min(col_end, l["x0"] + 70))
            s["left"] = l["x0"]
            s["right"] = max(l["x0"] + 8, min(cap, page_w - MARGIN))
            continue
        if mates:
            s["right"] = max(s["right"], lim)
            continue
        if abs(cx - page_w / 2) < 12 and w < page_w * 0.55:
            u["align"] = "center"
            half = max(w * 0.75, 0.5 * w + 40)
            s["left"] = max(MARGIN, page_w / 2 - half)
            s["right"] = min(page_w - MARGIN, page_w / 2 + half)
        elif l["x0"] > page_w * 0.6 and l["x1"] > page_w - 110:
            u["align"] = "center"
            half_max = max(w * 0.5, min(cx - MARGIN, page_w - MARGIN - cx))
            half = min(half_max, w * 0.5 + max(w * 0.5, 40))
            s["left"] = cx - half; s["right"] = cx + half
        else:
            s["right"] = max(s["right"], lim)
    return slots

def free_rects(page, units):
    """Obstáculos à extensão; só o fundo de página inteira não delimita a coluna."""
    occ = []
    for u in units:
        for l in u["lines"]:
            for bb in l["bboxes"]: occ.append(pymupdf.Rect(bb))
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        if b["type"] == 0: occ.append(pymupdf.Rect(b["bbox"]))
    for d in page.get_drawings():
        r = d["rect"] + (-0.5, -0.5, 0.5, 0.5)
        if not r.contains(page.rect): occ.append(r)
    for im in page.get_image_info():
        r = pymupdf.Rect(im["bbox"])
        if not r.contains(page.rect): occ.append(r)
    return occ

def _table_cell_shape(u):
    """Corpo curto de tabela (ganchos 1d12 etc.), sem olhar vizinhos."""
    if u.get("pt") is None or u.get("framed") or u.get("bullet"):
        return False
    if u.get("align") not in ("left", "justify"):
        return False
    n = len(u.get("lines") or [])
    if n < 1 or n > 5:
        return False
    return u["lines"][0]["size"] <= 12

def _column_bases_below(u, units):
    x0 = min(l["x0"] for l in u["lines"])
    x1 = max(l["x1"] for l in u["lines"])
    last = max(l["base"] for l in u["lines"])
    return [l["base"] for v in units if v is not u for l in v["lines"]
            if l["x1"] > x0 and l["x0"] < x1 and l["base"] > last + 2]

def _interior_table_gap(u, units):
    """Folga de faixa até o próximo item da coluna (não rodapé distante)."""
    if not _table_cell_shape(u):
        return False
    p = u.get("pitch") or u["lines"][0]["size"] * 1.4
    below = _column_bases_below(u, units)
    if not below:
        return False
    gap = min(below) - max(l["base"] for l in u["lines"])
    return 1.05 * p <= gap <= 5.5 * p

def _table_predecessor(u, units):
    """Unidade imediatamente acima na mesma coluna, se houver."""
    if not _table_cell_shape(u):
        return None
    x0 = min(l["x0"] for l in u["lines"])
    x1 = max(l["x1"] for l in u["lines"])
    first = min(l["base"] for l in u["lines"])
    best, best_base = None, None
    for v in units:
        if v is u or not _table_cell_shape(v):
            continue
        if max(l["x1"] for l in v["lines"]) <= x0 or min(l["x0"] for l in v["lines"]) >= x1:
            continue
        vlast = max(l["base"] for l in v["lines"])
        if vlast >= first - 2:
            continue
        if best_base is None or vlast > best_base:
            best, best_base = v, vlast
    return best

def compact_table_cell(u, units):
    """Célula de tabela densa: interior com vizinho abaixo, ou última linha da coluna.

    A última linha não tem vizinho de gancho (só rodapé/número de página fora da
    coluna) — ainda assim herda a faixa se o predecessor for célula interior.
    """
    if _interior_table_gap(u, units):
        return True
    pred = _table_predecessor(u, units)
    if pred is None or not _interior_table_gap(pred, units):
        return False
    p = u.get("pitch") or u["lines"][0]["size"] * 1.4
    gap = min(l["base"] for l in u["lines"]) - max(l["base"] for l in pred["lines"])
    return 1.05 * p <= gap <= 5.5 * p

def extension_blocked(r, occ, table_band=False):
    """Obstáculos à vaga extra. Em faixa de tabela, ignora só fill zebra — filetes bloqueiam."""
    for o in occ:
        if not r.intersects(o):
            continue
        if table_band:
            if 2.5 < o.height <= 3.5 * max(r.height, 1) and o.width >= 0.85 * r.width:
                continue
            if o.height >= 6 * r.height and o.width >= 1.5 * r.width:
                continue
        return True
    return False

def add_extension(slots, units, occ, page_h):
    """Acrescenta linhas virtuais abaixo do fim de um bloco quando há folga.

    Prosa de coluna: evita vão estrutural (>1.6×pitch). Célula de tabela densa:
    usa a folga da faixa **acima do filete** (e do próximo item); última linha
    até o filete/ornamento inferior — nunca atravessar a linha da grade.
    """
    out = []
    occ = list(occ)
    for i, s in enumerate(slots):
        out.append(s)
        nxt = slots[i + 1] if i + 1 < len(slots) else None
        u = units[s["u"]] if s["u"] is not None else None
        if u is None or u.get("pt") is None or u.get("framed"):
            continue
        size = u["lines"][0]["size"]
        p = u.get("pitch") or size * 1.4
        if nxt is not None and same_family(units[nxt["u"]]["key"], u["key"]) and linked(s, nxt, p, False):
            continue
        table_band = compact_table_cell(u, units)
        below = [l["base"] for v in units if v is not u for l in v["lines"]
                 if l["x1"] > s["left"] and l["x0"] < s["right"] and l["base"] > s["base"] + 2]
        if below:
            gap = min(below) - s["base"]
            if not table_band and gap > 1.6 * p:
                continue
        base = s["base"]
        limit = page_h - BOTTOM
        above_ink = max(l["base"] - bb[1] for l in u["lines"] for bb in l["bboxes"])
        below_ink = max(bb[3] - l["base"] for l in u["lines"] for bb in l["bboxes"])
        if table_band:
            slot_w = max(1.0, s["right"] - s["left"])
            seps = [o.y0 for o in occ
                    if o.height <= 2.5 and o.width >= 0.6 * slot_w
                    and o.y0 > s["base"] + 1 and o.x1 > s["left"] and o.x0 < s["right"]]
            if seps:
                limit = min(limit, min(seps) - below_ink - 0.15)
            if below and (min(below) - s["base"]) <= 5.5 * p:
                limit = min(limit, min(below) - 0.55 * p)
        else:
            edge = min((o.y0 for o in occ if s["base"] < o.y0 and o.x1 > s["left"] and o.x0 < s["right"]),
                       default=limit)
            if edge < limit - 0.5 * p:
                continue
            limit = min(edge, limit)
            if below:
                limit = min(limit, min(below) - 0.5 * p)
        extra = 3 if table_band else 2
        for _ in range(extra):
            base += p
            r = pymupdf.Rect(s["left"], base - above_ink, s["right"], base + below_ink)
            if r.y1 > limit - 0.1 or extension_blocked(r, occ, table_band):
                break
            out.append({"u": None, "after": s["u"], "fam": u["key"], "left": s["left"],
                        "right": s["right"], "base": base, "full": False})
            occ.append(r)
    return out

def linked(a, b, pitch, jump=True):
    if a.get("u") is None and b.get("u") is not None and "after" in a:
        if b["u"] != a["after"]:
            return False
        return jump
    d = b["base"] - a["base"]
    tol = 60 if (a.get("u") is not None and a.get("u") == b.get("u")) else 40
    if 0.5 * pitch <= d <= 1.6 * pitch and abs(b["left"] - a["left"]) < tol: return True
    if jump and abs(d) > pitch and abs(b["left"] - a["left"]) > 40: return True
    return False

def prose(u):
    return (u.get("pt") is not None and not u["bullet"] and u["align"] in ("left", "justify")
            and (len(u["lines"]) > 1 or u["lines"][0]["raw"].rstrip().endswith((".", "!", "?", "…"))))

def can_lend(a, b):
    if (a.get("framed") or b.get("framed") or a["key"] != b["key"]
            or a.get("pt") is None or b.get("pt") is None
            or "#" in a["uid"] or "#" in b["uid"]
            or leader_unit(a) or leader_unit(b)
            or irregular_widths(a) or irregular_widths(b)
            or irregular_lefts(a) or irregular_lefts(b)):
        return False
    if a["bullet"] and b["bullet"]:
        return abs(a["hang"] - b["hang"]) < 1 and abs(a["lines"][0]["x0"] - b["lines"][0]["x0"]) < 3
    return prose(a) and prose(b)


def flow_start(sl, pos, anchor, units, ui, pitch):
    i = max(pos, anchor)
    while i > pos:
        prev, dest = sl[i-1], sl[anchor]
        if (prev["u"] is None or not can_lend(units[prev["u"]], units[ui])
                or abs(sl[i]["base"] - prev["base"] - pitch) > 0.6
                or abs(dest["left"] - prev["left"]) > 3):
            break
        i -= 1
    return i

def compact_line_bases(lines, pitch):
    for i in range(1, len(lines)):
        a, b = lines[i - 1], lines[i]
        if leader_unit(a["u"]) or leader_unit(b["u"]):
            continue
        if abs(a["slot"]["left"] - b["slot"]["left"]) > 15:
            continue
        rights = [ln["slot"]["right"] - ln["slot"]["left"] for ln in (a, b)]
        if max(rights) - min(rights) > 24:
            continue
        gap = b["slot"]["base"] - a["slot"]["base"]
        if not (1.2 * pitch < gap <= 3.5 * pitch):
            continue
        dy = gap - pitch
        left0 = b["slot"]["left"]
        for j in range(i, len(lines)):
            if abs(lines[j]["slot"]["left"] - left0) > 15:
                break
            if leader_unit(lines[j]["u"]):
                break
            s = dict(lines[j]["slot"])
            s["base"] -= dy
            lines[j]["slot"] = s

_ink_extent_cache = {}

def font_ink_extents(k, z):
    """Mede acima/abaixo da baseline no TextWriter (ascender do File ≠ ink real)."""
    key = (k, round(z, 2))
    if key in _ink_extent_cache:
        return _ink_extent_cache[key]
    f = font_for(k)
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=80)
    tw = pymupdf.TextWriter(page.rect)
    base = 50.0
    tw.append((20, base), "ÁHÓJgypq", font=f, fontsize=z)
    tw.write_text(page)
    above = below = 0.0
    for b in page.get_text("rawdict")["blocks"]:
        if b.get("type") != 0:
            continue
        for line in b["lines"]:
            for s in line["spans"]:
                for c in s.get("chars") or []:
                    if not (c.get("c") or "").strip():
                        continue
                    above = max(above, base - c["bbox"][1])
                    below = max(below, c["bbox"][3] - base)
    doc.close()
    if above < 0.5:
        above = f.ascender * z
    if below < 0.1:
        below = abs(f.descender) * z
    _ink_extent_cache[key] = (above, below)
    return above, below

def center_short_display(lines):
    """Display EN com várias linhas: se o PT usou menos, centra na faixa vertical EN."""
    groups = {}
    for ln in lines:
        groups.setdefault(ln["u"]["uid"], []).append(ln)
    for lns in groups.values():
        u = lns[0]["u"]
        n_en = len(u.get("lines") or [])
        if n_en < 2 or len(lns) >= n_en:
            continue
        if max(l.get("size") or 0 for l in u["lines"]) < 14:
            continue
        en_mid = (u["lines"][0]["base"] + u["lines"][-1]["base"]) / 2
        pt_mid = (lns[0]["slot"]["base"] + lns[-1]["slot"]["base"]) / 2
        dy = en_mid - pt_mid
        if abs(dy) < 0.25:
            continue
        for ln in lns:
            s = dict(ln["slot"])
            s["base"] += dy
            ln["slot"] = s

def align_display_ink(lines):
    """Alinha o centro óptico do display PT ao ink EN (faces substitutas diferem)."""
    groups = {}
    for ln in lines:
        groups.setdefault(ln["u"]["uid"], []).append(ln)
    for lns in groups.values():
        u = lns[0]["u"]
        if max(l.get("size") or 0 for l in u["lines"]) < 14:
            continue
        boxes = [bb for l in u["lines"] for bb in l.get("bboxes") or []]
        if not boxes:
            continue
        en_mid = (min(bb[1] for bb in boxes) + max(bb[3] for bb in boxes)) / 2
        z = kparts(u["key"])[0] * lns[0]["meas"].s
        above, below = font_ink_extents(u["key"], z)
        pt_mid = (min(ln["slot"]["base"] for ln in lns) - above
                  + max(ln["slot"]["base"] for ln in lns) + below) / 2
        dy = en_mid - pt_mid
        if abs(dy) < 0.25:
            continue
        for ln in lns:
            s = dict(ln["slot"])
            s["base"] += dy
            ln["slot"] = s

def layout_flow(units, idxs, slots_all, scale, pitch, anyjump=False):
    sl = [s for s in slots_all if s["u"] in idxs or (s["u"] is None and s.get("after") in idxs)]
    anchor = {}
    for i, s in enumerate(sl):
        anchor.setdefault(s["u"], i)
    pos = 0
    out = []
    for ui in idxs:
        u = units[ui]
        if u.get("pt") is None:
            pos = max(pos, anchor[ui] + len(u["lines"])); continue
        start = flow_start(sl, pos, anchor[ui], units, ui, pitch)
        if start >= len(sl): return None
        if start > anchor[ui] and not linked(sl[start - 1], sl[start], pitch, anyjump):
            return None
        unit_sc = key_is_smallcaps(u["key"])
        meas = Meas(scale, u.get("track", 0) * scale, unit_sc, u.get("icons"),
                    u.get("letter_space"), u.get("word_space"))
        ws, gap_kinds = words(u["pt"], u["key"], caps=unit_sc)
        is_leader = leader_unit(u)
        i = start
        first = True
        while ws:
            if i >= len(sl): return None
            if i > start and not linked(sl[i - 1], sl[i], pitch, anyjump or sl[i]["u"] == ui): return None
            s = sl[i]
            owner = s["u"] if s["u"] is not None else s["after"]
            if owner != ui and (is_leader or s["u"] is None or not can_lend(u, units[owner])):
                return None
            off = (u["indent"] if first else 0) + (u["hang"] if (u["bullet"] and not first) else 0)
            if u["bullet"] and first: off = u["hang"]
            avail = s["right"] - s["left"] - off
            if owner != ui:
                avail = max(avail, sl[anchor[ui]]["right"] - sl[anchor[ui]]["left"] - off)
            if is_leader:
                parts = leader_parts(u["pt"])
                if parts:
                    title, num = parts
                    tw = meas.piece_w(title, u["key"])
                    nw = meas.piece_w(num, u["key"])
                    gap = avail - tw - nw
                    if gap < meas.space_w(u["key"]) * 0.5:
                        return None
                    line = [[[title, u["key"]]], [[num, u["key"]]]]
                    wsum = tw + nw
                    slot = s
                    out.append({"slot": slot, "u": u, "words": line, "gaps": ["letter"],
                                "x": slot["left"] + off, "avail": avail,
                                "last": True, "first": first, "meas": meas, "wsum": wsum,
                                "leader": {"title": title, "num": num}})
                    ws = []; gap_kinds = []
                    first = False
                    i += 1
                    break
            line, line_gaps, wsum = [], [], 0
            while ws:
                w = ws[0]
                ww = meas.word_w(w)
                gkind = gap_kinds[0] if line and gap_kinds else "letter"
                sp = meas.gap_w(u["key"], gkind) * (0.8 if u["align"] == "justify" and gkind == "letter" else 1) if line else 0
                if wsum + sp + ww <= avail + 0.3:
                    if line:
                        line_gaps.append(gkind)
                        if gap_kinds: gap_kinds.pop(0)
                    line.append(w); wsum += sp + ww; ws.pop(0)
                else:
                    h = None
                    if max(l.get("size") or 0 for l in u["lines"]) < 14:
                        h = hyph_split(w, meas, avail - wsum - sp)
                    if h:
                        if line:
                            line_gaps.append(gkind)
                            if gap_kinds: gap_kinds.pop(0)
                        line.append(h[0]); ws[0] = h[1]
                        wsum += sp + meas.word_w(h[0])
                    elif not line:
                        line.append(w); ws.pop(0); wsum = ww
                    break
            last = not ws
            slot = s
            if owner != ui:
                slot = dict(s)
                slot["right"] = max(s["right"], sl[anchor[ui]]["right"])
                slot["left"] = sl[anchor[ui]]["left"]
            out.append({"slot": slot, "u": u, "words": line, "gaps": line_gaps,
                        "x": slot["left"] + off, "avail": avail,
                        "last": last, "first": first, "meas": meas, "wsum": wsum})
            first = False
            i += 1
        pos = i
    for ln in out:
        if ln["wsum"] > ln["avail"] + 1.5: return None
    compact_line_bases(out, pitch)
    center_short_display(out)
    align_display_ink(out)
    return out

def emergency(units, i, slots, pitch):
    """Último recurso: vagas próprias, incluindo apenas extensões já verificadas."""
    for sc in (.70, .65, .60):
        r = layout_flow(units, [i], slots, sc, pitch)
        if r is not None: return r
    raise ValueError(f'EMERGENCIA FALHOU {units[i]["uid"]}: texto não cabe nas vagas seguras')


def prepare_list_markers(page, lines):
    first = [ln for ln in lines if ln["first"] and ln["u"]["bullet"]]
    if not first: return
    spans = [s for b in page.get_text("dict", flags=0)["blocks"] for l in b["lines"]
             for s in l["spans"] if s["font"].split("+")[-1].startswith("ZapfDingbats")]
    for ln in first:
        u, dest = ln["u"], ln["slot"]
        l = u["lines"][0]
        src = next((s for s in spans if l["x0"]-.1 <= s["origin"][0] < l["tx0"]+.1
                    and abs(s["origin"][1]-l["base"]) < 1), None)
        if src is None:  # Older / externally extracted list metadata.
            ln["marker"] = (l["raw"].lstrip()[:1], BULLET_KEY or u["key"], dest["left"], dest["base"])
        elif abs(dest["left"]-l["x0"]) < .02 and abs(dest["base"]-l["base"]) < .02:
            u["keep_marker_to"] = src["bbox"][2] + .01
        else:
            key = f'{src["font"].split("+")[-1]}|{src["size"]}|{src["color"]:06x}'
            ln["marker"] = (src["text"], key, src["origin"][0]+dest["left"]-l["x0"],
                            src["origin"][1]+dest["base"]-l["base"])


def line_gaps(ln):
    gaps = ln.get("gaps")
    n = max(0, len(ln["words"]) - 1)
    if gaps is None:
        return ["letter"] * n
    if len(gaps) < n:
        return list(gaps) + ["letter"] * (n - len(gaps))
    return gaps[:n]

def line_nat(ln):
    u, meas, wds = ln["u"], ln["meas"], ln["words"]
    gaps = line_gaps(ln)
    return sum(meas.word_w(w) for w in wds) + sum(meas.gap_w(u["key"], g) for g in gaps)

def pen(ln):
    u, meas, s, wds = ln["u"], ln["meas"], ln["slot"], ln["words"]
    nat = line_nat(ln)
    x, extra = ln["x"], 0
    gaps = line_gaps(ln)
    if u["align"] == "justify" and not ln["last"] and len(wds)>1:
        extra = (ln["avail"]-nat)/(len(wds)-1)
        if extra > meas.space_w(u["key"])*3: extra = 0
    elif u["align"] == "center":
        x = (s["left"]+s["right"]-nat)/2
    elif u["align"] == "right":
        x = s["right"]-nat
    return x, extra, x+nat+(len(wds)-1)*extra


def frame_offsets(lines, frames):
    offsets = {}
    for uid,f in frames.items():
        group = [ln for ln in lines if ln["u"]["uid"]==uid]
        if not group: continue
        ink = [pen(ln) for ln in group]
        left, right = min(a for a,_,_ in ink),max(b for _,_,b in ink)
        dx = (f["x"]+f["r"]-left-right)/2
        for ln in group:
            ln["dx"] = dx
        if f["movable"]:
            dy = group[0]["slot"]["base"]-group[0]["u"]["lines"][0]["base"]
            for i,shift in zip(f["ids"],(left+dx-f["x"],right+dx-f["r"])):
                if max(abs(shift),abs(dy))>.03:
                    offsets[i] = shift,dy
    return offsets


def append_piece(tw, f, x, y, t, z, meas, k, wi=0):
    if meas.piece_sc(k):
        zz = z * meas.s * SC_FAKE
        for ci, ch in enumerate(t):
            tw.append((x, y), ch, font=f, fontsize=zz)
            x += f.text_length(ch, zz)
            if ci < len(t) - 1:
                x += meas.tr
        return x
    if meas.tr:
        for ci, ch in enumerate(t):
            tw.append((x, y), ch, font=f, fontsize=z * meas.s)
            x += f.text_length(ch, z * meas.s)
            if ci < len(t) - 1:
                x += meas.tr
        return x
    tw.append((x, y), t, font=f, fontsize=z * meas.s)
    return x + f.text_length(t, z * meas.s)

def draw_leader_line(page, ln, tws):
    u, meas, s = ln["u"], ln["meas"], ln["slot"]
    info = ln["leader"]
    title, num = info["title"], info["num"]
    x = ln["x"] + ln.get("dx", 0)
    y = s["base"]
    z, col = kparts(u["key"])
    f = font_for(u["key"])
    tw = tws.setdefault(col, pymupdf.TextWriter(page.rect))
    x = append_piece(tw, f, x, y, title, z, meas, u["key"], 0)
    num_w = meas.piece_w(num, u["key"])
    right = s["right"] + ln.get("dx", 0)
    num_x = right - num_w
    dot = "."
    dw = f.text_length(dot, z * meas.s)
    gap = num_x - x
    if dw > 0 and gap > dw * 1.5:
        n = max(1, int(gap / dw))
        while n > 1 and x + n * dw > num_x - 0.5:
            n -= 1
        for _ in range(n):
            tw.append((x, y), dot, font=f, fontsize=z * meas.s)
            x += dw
    append_piece(tw, f, num_x, y, num, z, meas, u["key"], 0)

def draw_lines(page, lines):
    tws = {}
    for ln in lines:
        u, meas, s = ln["u"], ln["meas"], ln["slot"]
        wds = ln["words"]
        if not wds: continue
        if ln.get("leader"):
            draw_leader_line(page, ln, tws)
            continue
        x, extra, _ = pen(ln)
        x += ln.get("dx",0)
        y = s["base"]
        if "marker" in ln:
            glyph, bk, bx, by = ln["marker"]
            bz, bcol = kparts(bk)
            tw = tws.setdefault(bcol, pymupdf.TextWriter(page.rect))
            tw.append((bx, by), glyph, font=font_for(bk), fontsize=bz)
        gaps = line_gaps(ln)
        for wi, w in enumerate(wds):
            for t, k in w:
                if t in meas.icons:
                    inline_art.draw(page, meas.icons[t], x, y)
                    x += meas.piece_w(t, k)
                    continue
                z, col = kparts(k)
                f = font_for(k)
                tw = tws.setdefault(col, pymupdf.TextWriter(page.rect))
                x = append_piece(tw, f, x, y, t, z, meas, k, wi)
            if wi < len(wds) - 1:
                x += meas.gap_w(u["key"], gaps[wi] if wi < len(gaps) else "letter") + extra
    for col, tw in tws.items():
        tw.write_text(page, color=col)
    # Sublinhado: a faixa original (fração da linha) vira a mesma fração do texto novo.
    for ln in lines:
        for ul in ln.get("underlines", ()) if ln["words"] else ():
            x0, _, x1 = pen(ln)
            x0, x1 = x0 + ln.get("dx", 0), x1 + ln.get("dx", 0)
            span = ul["lx1"] - ul["lx0"]
            if span <= 0 or x1 <= x0: continue
            a = x0 + (ul["x0"] - ul["lx0"]) / span * (x1 - x0)
            b = x0 + (ul["x1"] - ul["lx0"]) / span * (x1 - x0)
            y = ul["y"] + (ln["slot"]["base"] - ul["base"])
            shape = page.new_shape()
            shape.draw_line(pymupdf.Point(a, y), pymupdf.Point(b, y))
            shape.finish(color=ul["color"], width=ul["width"], closePath=False, stroke_opacity=ul["opacity"])
            shape.commit()

def tracking_for(u):
    if u["align"] == "justify": return 0
    z, _ = kparts(u["key"])
    measured = [l["lgap"] for l in u["lines"] if "lgap" in l]
    if measured:
        t = statistics.median(measured)
        if not (0.04 * z < t < 0.5 * z):
            t = 0
    else:
        f = font_for(u["key"])
        vals = []
        for l in u["lines"]:
            if l.get("icons"): continue
            raw = l["raw"].strip().lstrip("♦").strip()
            if len(raw) < 3: continue
            nat = f.text_length(raw, z)
            real = l["x1"] - l["tx0"]
            if nat <= 0 or real <= nat: continue
            if (real - nat) > 0.25 * nat: continue
            vals.append((real - nat) / (len(raw) - 1))
        if not vals: return 0
        t = statistics.median(vals)
        if not (0.04 * z < t < 0.35 * z):
            return 0
    pt = u.get("pt")
    size = max(l.get("size") or 0 for l in u["lines"])
    if pt and t > 0 and len(u["lines"]) <= 3 and size < 14:
        plain = scrub_controls(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", pt))
        if len(plain) > 1:
            f = font_for(u["key"])
            en_w = max(l["x1"] - l["tx0"] for l in u["lines"])
            fit = (en_w - f.text_length(plain, z)) / (len(plain) - 1)
            if fit < t:
                t = max(0.0, fit)
    return t

def underlines(page, units, changed, icon_boxes):
    """Sublinhados/decorações são traçados finos sob o texto (não fonte). Devolve os traçados
    que ficam sob linhas traduzidas, com a faixa horizontal original, para apagá-los e
    redesenhá-los na largura do texto novo. Traçados de arte inline ficam de fora."""
    strokes = []
    for d in page.get_drawings():
        if d["fill"] is not None or d["color"] is None or len(d["items"]) != 1 or d["items"][0][0] != "l":
            continue
        p1, p2 = d["items"][0][1], d["items"][0][2]
        if abs(p1.y - p2.y) > 0.6 or abs(p1.x - p2.x) < 3: continue
        if any(pymupdf.Rect(b).contains(d["rect"]) for b in icon_boxes): continue
        strokes.append(d)
    out, used = [], set()
    for i in changed:
        u = units[i]
        for l in u["lines"]:
            ext = pymupdf.Rect(l["bboxes"][0])
            for bb in l["bboxes"][1:]: ext |= pymupdf.Rect(bb)
            for d in strokes:
                if d["seqno"] in used: continue
                p1, p2 = d["items"][0][1], d["items"][0][2]
                y = (p1.y + p2.y) / 2
                if not (l["base"] - 0.2 * l["size"] <= y <= l["base"] + 0.5 * l["size"]): continue
                x0, x1 = sorted((p1.x, p2.x))
                if x0 < ext.x0 - 1.5 or x1 > ext.x1 + 1.5: continue
                used.add(d["seqno"])
                out.append({"unit": u, "base": l["base"], "lx0": ext.x0, "lx1": ext.x1, "x0": x0, "x1": x1, "y": y,
                            "color": d["color"], "width": d["width"] or 0.33, "opacity": d.get("stroke_opacity", 1) or 1,
                            "rect": pymupdf.Rect(x0 - .5, y - .6, x1 + .5, y + .6)})
    return out

def erase_underlines(page, uls):
    if not uls: return
    # Separate pass, as with inline art: removes only the stroke fully inside each tiny box.
    for ul in uls:
        page.add_redact_annot(ul["rect"], fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                          text=pymupdf.PDF_REDACT_TEXT_NONE)

def unit_ink_rect(u):
    r = None
    for l in u.get("lines") or []:
        for bb in l.get("bboxes") or []:
            br = pymupdf.Rect(bb)
            r = br if r is None else (r | br)
    return r

def redact_core(rect):
    r = pymupdf.Rect(rect)
    r.y0 += r.height * 0.2
    r.y1 -= r.height * 0.2
    return r

def measure_letterspace_gaps(page, u):
    """Mede vão entre letras vs entre palavras no ink EN (letterspaced)."""
    letter, word = [], []
    for l in u.get("lines") or []:
        y0 = min(bb[1] for bb in l["bboxes"]) - 1
        y1 = max(bb[3] for bb in l["bboxes"]) + 1
        x0, x1 = l["x0"] - 2, l["x1"] + 2
        chars = []
        for b in page.get_text("rawdict")["blocks"]:
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                for s in line["spans"]:
                    for c in s.get("chars") or []:
                        ch = c.get("c") or ""
                        if not ch.strip():
                            continue
                        cx = (c["bbox"][0] + c["bbox"][2]) / 2
                        cy = (c["bbox"][1] + c["bbox"][3]) / 2
                        if x0 <= cx <= x1 and y0 <= cy <= y1:
                            chars.append((ch, c["bbox"][0], c["bbox"][2]))
        chars.sort(key=lambda t: t[1])
        ded = []
        for c in chars:
            if ded and abs(c[1] - ded[-1][1]) < 1:
                continue
            ded.append(c)
        if len(ded) < 3:
            continue
        spans = [ded[i + 1][1] - ded[i][2] for i in range(len(ded) - 1)]
        med = statistics.median(spans)
        thr = max(med * 1.7, med + 4)
        for sp in spans:
            (word if sp > thr else letter).append(sp)
    if not letter:
        return None, None
    lg = statistics.median(letter)
    wg = statistics.median(word) if word else lg * 2.75
    return lg, wg

def attach_letterspace_metrics(page, units, changed):
    for i in changed:
        u = units[i]
        src = u.get("text") or ""
        pt = u.get("pt") or ""
        if not (is_letterspaced_text(src) or is_letterspaced_text(pt)):
            continue
        lg, wg = measure_letterspace_gaps(page, u)
        if lg is None:
            z, _ = kparts(u["key"])
            lg = font_for(u["key"]).text_length(" ", z) + max(u.get("track") or 0, 0) * 2
            wg = lg * 2.75
        u["letter_space"] = lg
        u["word_space"] = wg

def force_collateral_redraw(units, changed):
    """Unidades intactas cujo ink cruza a redação de outra devem ser redesenhadas;
    senão a remoção vizinha come letras (ex. CHAPTER sobre DRUSKENVALD)."""
    pending = set(changed)
    done = set()
    while pending:
        i = pending.pop()
        done.add(i)
        ri = unit_ink_rect(units[i])
        if ri is None or ri.is_empty:
            continue
        core_i = redact_core(ri)
        if core_i.is_empty:
            continue
        for j, u in enumerate(units):
            if j in done or j in pending:
                continue
            rj = unit_ink_rect(u)
            if rj is None or rj.is_empty:
                continue
            hit = core_i & redact_core(rj)
            if hit.is_empty or abs(hit) < 8:
                continue
            if u.get("pt") is None:
                u["pt"] = u["text"]
                u["icons"] = {m: dict(icon, base=l["base"]) for l in u["lines"]
                              for m, icon in l.get("icons", {}).items()}
            pending.add(j)
    return sorted(done)

def render_page(page, units, trans, report):
    if not units: return
    changed = []
    for i, u in enumerate(units):
        pt = trans.get(u["uid"])
        if pt is None or pt == u["text"]:
            u["pt"] = None
        else:
            u["icons"] = {m: dict(icon, base=l["base"]) for l in u["lines"]
                          for m, icon in l.get("icons", {}).items()}
            if Counter(inline_art.MARKER.findall(pt)) != Counter(u["icons"].keys()):
                raise ValueError(f'{u["uid"]}: mantenha cada marcador [[icon:N]] uma vez na tradução')
            u["pt"] = pt; changed.append(i)
        u.pop("keep_marker_to", None)
        u.pop("framed", None)
    if not changed: return
    changed = force_collateral_redraw(units, changed)
    attach_letterspace_metrics(page, units, changed)
    for u in units:
        u["track"] = tracking_for(u)
    for u in units:
        L = u["lines"]
        ps = [b["base"] - a["base"] for a, b in zip(L, L[1:]) if 0 < b["base"] - a["base"] < 3 * L[0]["size"]]
        u["pitch"] = statistics.median(ps) if ps else None
    # passo típico por família, para unidades de uma linha
    for u in units:
        if u["pitch"] is None:
            cand = [v["pitch"] for v in units if v["pitch"] and same_family(v["key"], u["key"])]
            u["pitch"] = statistics.median(cand) if cand else u["lines"][0]["size"] * 1.4
    occ = free_rects(page, units)
    frames = flow_bands.framed_units(page, units)
    original = build_slots(units, page.rect.width)
    for s in original:
        u = units[s["u"]]
        f = frames.get(u["uid"])
        if f:
            u["framed"] = True
            u["indent"] = 0
            # Sub-point metric differences alone should not shrink a one-line
            # callout. There must still be ink-free padding to each ornament.
            slack = min(.5,(f["x"]-f["boxes"][0].x1)/2,(f["boxes"][1].x0-f["r"])/2
                        ) if len(u["lines"])==1 and f["movable"] else 0
            s.update(left=f["x"]-slack,right=f["r"]+slack)
    slots = add_extension(original, units, occ, page.rect.height)
    # fluxos: unidades da mesma família tipográfica
    flows = []
    for i, u in enumerate(units):
        for fl in flows:
            if same_family(units[fl[0]]["key"], u["key"]):
                fl.append(i); break
        else:
            flows.append([i])
    page_lines = []
    for fl in flows:
        if not any(units[i]["pt"] is not None for i in fl): continue
        ps = []
        for i in fl:
            L = units[i]["lines"]
            ps += [b["base"] - a["base"] for a, b in zip(L, L[1:]) if 0 < b["base"] - a["base"] < 40]
        pitch = statistics.median(ps) if ps else kparts(units[fl[0]]["key"])[0] * 1.4
        # segmentos: unidades encadeadas sem salto de coluna nem espaço entre si
        fsl = [s_ for s_ in slots if s_["u"] in fl]
        first = {}; lastsl = {}
        for s_ in fsl:
            first.setdefault(s_["u"], s_); lastsl[s_["u"]] = s_
        segs = []
        for i in fl:
            if segs and linked(lastsl[segs[-1][-1]], first[i], pitch, False):
                segs[-1].append(i)
            else:
                segs.append([i])
        SC = (1, .98, .96, .94, .92, .90, .88, .86, .84, .82, .80, .77, .74, .70)

        def fit(group, sc, anyjump=False):
            # Prosa: vagas originais antes da extensão (não antecipar a coluna
            # seguinte). Célula de tabela: preferir a faixa estendida na mesma
            # escala — senão a escada SC encolhe a última linha sem usar a banda.
            table = any(compact_table_cell(units[i], units) for i in group)
            pools = (slots, original) if table else (original, slots)
            for pool in pools:
                result = layout_flow(units, group, pool, sc, pitch, anyjump=anyjump)
                if result is not None: return result
            return None

        seg_res = []
        for seg in segs:
            if not any(units[i]["pt"] is not None for i in seg): continue
            res, used = None, None
            for sc in SC:
                res = fit(seg, sc)
                if res is not None: used = sc; break
            seg_res.append((seg, res, used))
        worst = min([u_ if u_ else 0 for _, _, u_ in seg_res] or [1])
        whole = None
        if worst < 0.94 and len(seg_res) > 1:
            for sc in SC:
                if sc <= worst: break
                r = fit(fl, sc, anyjump=True)
                if r is not None: whole = (r, sc); break
        if whole:
            page_lines.extend(whole[0])
            if whole[1] < 0.95: report.append((page.number + 1, units[fl[0]]["uid"], f"escala {whole[1]:.2f} (fluxo)"))
            continue
        for seg, res, used in seg_res:
            if res is None:
                used = 0.70; res = []
                for i in seg:
                    if units[i]["pt"] is not None:
                        res.extend(emergency(units, i, slots, pitch))
                report.append((page.number + 1, units[seg[0]]["uid"], "NÃO COUBE"))
            elif used < 0.95:
                report.append((page.number + 1, units[seg[0]]["uid"], f"escala {used:.2f}"))
            page_lines.extend(res)
    home = [ln["slot"] for ln in page_lines]
    for ln in page_lines: ln["base0"] = ln["slot"]["base"]  # linha de base original da vaga, antes do pack
    while True:
        for ln,s in zip(page_lines,home):
            ln["slot"] = s
        flow_bands.pack(page, units, page_lines, frames)
        offsets = frame_offsets(page_lines, frames)
        fixed = False
        for uid,f in frames.items():
            shift = {i:offsets[i] for i in f["ids"] if i in offsets}
            if not f["movable"] or not shift:
                continue
            try:
                flow_bands.clip_edits(page,shift,0)  # read-only proof before erasing source text
            except (ValueError, KeyError, IndexError, AssertionError, RuntimeError):
                f["movable"] = False
                report.append((page.number+1,uid,"faixa ornamental fixa: recorte não isolável"))
                fixed = True
        if not fixed: break
    # Capture inline vectors before either redaction pass, only for translated units.
    icon_boxes = inline_art.capture(page, (units[i] for i in changed))
    ulines = underlines(page, units, changed, icon_boxes)
    prepare_list_markers(page, page_lines)
    floor = page.parent.xref_length()
    for i in changed:
        for n, l in enumerate(units[i]["lines"]):
            for bb in l["bboxes"]:
                r = pymupdf.Rect(bb); r.y0 += r.height * 0.2; r.y1 -= r.height * 0.2
                if n == 0 and "keep_marker_to" in units[i]:
                    r.x0 = max(r.x0, units[i]["keep_marker_to"])
                if not r.is_empty:
                    page.add_redact_annot(r, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    inline_art.erase(page, icon_boxes)
    erase_underlines(page, ulines)
    flow_bands.translate_forms(page, offsets, floor)
    for ln in page_lines:  # sublinhado segue a linha original que ele decorava
        ln["underlines"] = [ul for ul in ulines if ul["unit"] is ln["u"] and abs(ul["base"] - ln["base0"]) < 0.5]
    draw_lines(page, page_lines)

if __name__ == "__main__":
    a, b, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    src = pymupdf.open(SRC)
    doc = pymupdf.open()
    doc.insert_pdf(src, from_page=a - 1, to_page=b - 1, links=0)
    report = []
    for pno in range(a, b + 1):
        units = json.load(open(f"{W}/data/p{pno:03d}.json", encoding="utf-8"))
        tr = load_trans(pno)
        render_page(doc[pno - a], split_units(units, tr, page_w=doc[pno - a].rect.width), tr, report)
    doc.save(out, garbage=3, deflate=True)
    for r in report: print(*r)
