"""Aplica as traduções (trans/pNNN.txt) sobre as páginas originais, refluindo o texto
nas linhas originais (vagas). Uso: render.py PRIMEIRA ULTIMA SAIDA.pdf"""
import sys, json, os, re, glob, statistics
from collections import Counter
import pymupdf, pyphen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import SRC, W, FD, FAMILIES, FONTMAP, DEFAULT_FONT, SMALLCAPS, BULLET_KEY, LANG, MARGIN, BOTTOM, TEXT_STROKE, GUTTERS, key_is_smallcaps
import inline_art
import flow_bands
SC_FAKE = 0.8
styles = json.load(open(W + "/data/styles.json", encoding="utf-8"))
rev = {v: k for k, v in styles.items()}
dic = pyphen.Pyphen(lang=LANG)
TERM = tuple(".!?:…”\"’)")
_fc = {}
def _font_file(key):
    f = key.split("|")[0]
    for pre, file in FONTMAP:
        if key.startswith(pre) if "|" in pre else f.startswith(pre):
            return file
    return DEFAULT_FONT

def font_for(key):
    file = _font_file(key)
    if file not in _fc:
        _fc[file] = pymupdf.Font(fontfile=FD + file)
    return _fc[file]

def stroke_for(key):
    if not TEXT_STROKE:
        return None
    f = key.split("|")[0]
    for pre, spec in TEXT_STROKE.items():
        if key.startswith(pre) if "|" in pre else f.startswith(pre):
            return spec
    return None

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
    cols = _column_left_clusters(units)
    if any(abs(x0 - cleft) <= 4 for cleft in cols) or sum(1 for v in units if v.get("lines") and abs(v["lines"][0]["x0"] - x0) <= 2.0) >= 4:
        return None
    if abs(ocx - page_w / 2) <= 10 and w < page_w * 0.72:
        return page_w / 2
    best = None
    for cleft in cols:
        if cleft > x0 + 8:
            continue
        cright = _column_right(units, cleft, page_w)
        if cright is None or cright - cleft < 90:
            continue
        cmid = (cleft + cright) / 2
        left_pad, right_pad = x0 - cleft, cright - x1
        if left_pad <= (6 if display else 22):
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
    if display and not any(abs(x0 - cleft) <= 4 for cleft in cols):
        peers = []
        for v in units:
            if v is u or len(v.get("lines") or []) > 2:
                continue
            if max(l.get("size") or 0 for l in v["lines"]) < 14:
                continue
            vx0 = min(l["x0"] for l in v["lines"])
            if abs(vx0 - x0) <= 3:
                continue
            vcx = (vx0 + max(l["x1"] for l in v["lines"])) / 2
            if abs(vcx - ocx) <= 3:
                peers.append(vcx)
        if peers:
            return statistics.median(peers + [ocx])
    return None

UNICODE_BULLETS = ("•", "▪", "▸", "◆", "♦")

def _join_raw_lines(ls):
    """Recompõe texto EN de uma fatia de linhas, desfazendo hifens de fim de linha."""
    text = ""
    for l in ls:
        lt = (l.get("raw") or "").strip()
        if not text:
            text = lt
        elif text.endswith("\u00ad"):
            text = text[:-1] + lt
        elif text.endswith("-") and not text.endswith(" -"):
            text = (text[:-1] if text[-2:-1].islower() and lt[:1].islower() else text) + lt
        else:
            text = text.rstrip() + " " + lt
    return text.replace("\u00ad", "")

def split_units(units, trans, page_w=None):
    """Divide uids que usam chaves uid#n ou uid#a-b em subunidades preservando estilo."""
    out = []
    for u in units:
        prefix = u["uid"] + "#"
        ranges = []
        for k in trans:
            if not k.startswith(prefix):
                continue
            suf = k[len(prefix):]
            m = re.fullmatch(r"(\d+)(?:-(\d+))?", suf)
            if not m:
                continue
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) is not None else a
            if not (0 <= a <= b < len(u["lines"])):
                raise ValueError(f"{k}: faixa fora de 0..{len(u['lines']) - 1}")
            ranges.append((a, b, k))
        if ranges:
            ranges.sort(key=lambda r: (r[0], r[1]))
            for prev_r, cur_r in zip(ranges, ranges[1:]):
                if cur_r[0] <= prev_r[1]:
                    raise ValueError(f"{u['uid']}: faixas sobrepostas {prev_r[2]} e {cur_r[2]}")
            parent_center = (u.get("align") == "center"
                             or (page_w is not None and page_centered(u["lines"], page_w))
                             or (page_w is not None and column_center_axis(u, units, page_w) is not None))
            rmap = {a: (a, b, k) for a, b, k in ranges}
            idx = 0
            while idx < len(u["lines"]):
                if idx in rmap:
                    a, b, k = rmap[idx]
                    v = dict(u)
                    v["lines"] = u["lines"][a:b + 1]
                    v["uid"] = k
                    v["bullet"] = u["bullet"] and a == 0
                    v["text"] = _join_raw_lines(v["lines"])
                    if len(v["lines"]) != len(u["lines"]):
                        if not (u.get("hyph") and a < b):
                            v.pop("hyph", None)
                        v.pop("last_align", None)
                    if parent_center:
                        v["align"] = "center"
                    out.append(v)
                    idx = b + 1
                else:
                    l = u["lines"][idx]
                    v = dict(u)
                    v["lines"] = [l]
                    v["uid"] = f'{u["uid"]}#{idx}'
                    v["bullet"] = u["bullet"] and idx == 0
                    v["text"] = l.get("raw", "")
                    v.pop("hyph", None)
                    v.pop("last_align", None)
                    if parent_center:
                        v["align"] = "center"
                    out.append(v)
                    idx += 1
        else:
            out.append(u)
    return out

def load_trans(pno):
    f = f"{W}/trans/p{pno:03d}.txt"
    t = {}
    if os.path.exists(f):
        with open(f, encoding="utf-8") as source:
            for line in source:
                m = re.match(r"\s*(p\d{3}u\d{3}(?:#\d+(?:-\d+)?)?):\s?(.*)$", line.rstrip("\n"))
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
    bare_alpha = sum(1 for x in parts if len(x) == 1 and x.isalpha())
    return bare_alpha >= 3 and bare_alpha / len(parts) >= 0.6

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
    def __init__(self, scale, tracking=0.0, smallcaps=False, icons=None, letter_space=None, word_space=None, ws_fac=1.0, tr_em=0.0):
        self.s = scale; self.tr = tracking; self.sc = smallcaps
        self.icons = icons or {}
        self.letter_space = letter_space
        self.word_space = word_space
        self.ws_fac = ws_fac
        self.tr_em = tr_em
    def eff_tr(self, k):
        z, _ = kparts(k)
        return self.tr + self.tr_em * z * self.s
    def piece_sc(self, k):
        return span_smallcaps(k, self.sc)
    def piece_w(self, t, k):
        if t in self.icons:
            box = self.icons[t]["bbox"]
            return box[2] - box[0] + 2 * inline_art.PAD
        z, _ = kparts(k)
        f = font_for(k)
        ntr = max(0, len(t) - 1)
        tr = self.eff_tr(k)
        if self.piece_sc(k):
            zz = z * self.s * SC_FAKE
            return sum(f.text_length(ch, zz) for ch in t) + tr * ntr
        if tr:
            zz = z * self.s
            return sum(f.text_length(ch, zz) for ch in t) + tr * ntr
        return f.text_length(t, z * self.s)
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
        sp_nat = font_for(k).text_length(" ", z * self.s)
        tr = self.eff_tr(k)
        return max(0.42 * sp_nat, tr + sp_nat * self.ws_fac + tr)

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
    if re.search(r"(?:\.\s*){4,}", plain):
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

def _first_line_indent(u):
    L = u.get("lines") or []
    if len(L) < 2 or u.get("bullet"):
        return False
    ind = L[0]["x0"] - L[1]["x0"]
    if not (3.0 < ind < 45.0) or abs(L[1]["base"] - L[0]["base"]) >= 3 * L[0]["size"]:
        return False
    same_col = [l for l in L[1:] if abs(l["x0"] - L[1]["x0"]) < 45]
    if not same_col or any(abs(l["x0"] - L[1]["x0"]) > 4.0 for l in same_col):
        return False
    max_r = max(l["x1"] for l in same_col)
    return L[0]["x1"] >= max_r - 16.0 or len(same_col) == 1

def _hanging_indent(u):
    L = u.get("lines") or []
    if len(L) < 2:
        return False
    hang = L[1]["x0"] - L[0]["x0"]
    if not (3.0 < hang < 30.0) or abs(L[1]["base"] - L[0]["base"]) >= 3 * L[0]["size"]:
        return False
    same_col = [l for l in L[1:] if abs(l["x0"] - L[1]["x0"]) < 45]
    if not same_col or any(abs(l["x0"] - L[1]["x0"]) > 4.0 for l in same_col):
        return False
    max_r = max(l["x1"] for l in same_col)
    return L[0]["x1"] >= max_r - 16.0

def irregular_widths(u):
    L = u.get("lines") or []
    if len(L) < 2:
        return False
    fi = _first_line_indent(u)
    hi = _hanging_indent(u)
    if len(L) == 2:
        w0 = (L[0]["x1"] - L[1]["x0"]) if (fi or hi) else (L[0]["x1"] - L[0]["x0"])
        w1 = L[1]["x1"] - L[1]["x0"]
        return (w1 - w0) > 24
    if abs(L[-1]["x0"] - L[-2]["x0"]) <= 4 or L[-1]["x1"] <= max(l["x1"] for l in L[:-1]) + 2:
        non_last = L[:-1]
    else:
        non_last = L
    if len(non_last) < 2:
        return False
    w_eff = [l["x1"] - l["x0"] for l in non_last]
    if fi or hi:
        w_eff[0] = non_last[0]["x1"] - non_last[1]["x0"]
    return (max(w_eff) - min(w_eff)) > 24

def irregular_lefts(u):
    L = u.get("lines") or []
    if len(L) < 2:
        return False
    fi = _first_line_indent(u)
    hi = _hanging_indent(u)
    groups = []
    for idx, l in enumerate(L):
        x0 = L[1]["x0"] if (idx == 0 and (fi or hi)) else l["x0"]
        if not groups or (l["base"] < groups[-1][-1][1] - 5 and abs(x0 - groups[-1][0][0]) > 60):
            groups.append([(x0, l["base"])])
        else:
            groups[-1].append((x0, l["base"]))
    return any(len(g) >= 2 and (max(x for x, _ in g) - min(x for x, _ in g)) > 8 for g in groups)

def dual_band_headers(u):
    """Duas faixas/colunas no mesmo uid (ex. PLAYER OPTIONS | APPENDICES)."""
    lefts = [l["x0"] for l in u.get("lines") or []]
    return len(lefts) >= 2 and max(lefts) - min(lefts) > 80

def shaped_block(u):
    """Bloco com contorno (capitular, arte): vagas por linha, não recentralizar."""
    if dual_band_headers(u):
        return False
    return irregular_widths(u) or irregular_lefts(u)

def unit_en_hyph(u):
    """Detecta se a unidade EN usa hifenização (flag explícita ou quebra de palavra)."""
    if "hyph" in u:
        return bool(u["hyph"])
    L = u.get("lines") or []
    txt = scrub_controls(re.sub(r"<[^>]*>|\[\[icon:\d+\]\]", "", u.get("text") or ""))
    for a, b in zip(L, L[1:]):
        ra = (a.get("raw") or "").rstrip()
        rb = (b.get("raw") or "").lstrip()
        if not ra or not rb:
            continue
        if ra.endswith(("-", "\u00ad", "\u2010")) and not ra.endswith(" -"):
            return True
        if ra[-1].isalpha() and rb[0].islower():
            wa = re.search(r"([A-Za-zÀ-ÿ]+)$", ra)
            wb = re.match(r"^([A-Za-zÀ-ÿ]+)", rb)
            if wa and wb and (wa.group(1) + wb.group(1)) in txt:
                return True
    return False

def normalize_paragraph_styles(units, vlines=None, page_w=0):
    """Alinha estilo de parágrafo (align, last_align, justify_last, bullet_tab, hyph_mode) ao EN."""
    # A) Blocos centrados classificados incorretamente como justify.
    for u in units:
        L = u.get("lines") or []
        if u.get("align") != "justify" or len(L) < 2:
            continue
        if _first_line_indent(u) or _hanging_indent(u):
            continue
        cs = [(l["x0"] + l["x1"]) / 2 for l in L]
        nl = L[:-1]
        in_vcell = bool(vlines and _enclosing_vcell(L[0], vlines, page_w)[0] is not None)
        tight_cell_center = (in_vcell and max(cs) - min(cs) < 1.0 and max(l["x0"] for l in L) - min(l["x0"] for l in L) > 1.4)
        if tight_cell_center or (max(cs) - min(cs) < 2.2
                and max(l["x0"] for l in L) - min(l["x0"] for l in L) > 2.0
                and (len(nl) < 2
                     or max(l["x0"] for l in nl) - min(l["x0"] for l in nl) > 1.5
                     or max(l["x1"] for l in nl) - min(l["x1"] for l in nl) > 3.0)):
            u["align"] = "center"

    # B) Justificado com última linha centrada (ex.: células de itens).
    for u in units:
        if u.get("last_align"):
            continue
        L = u.get("lines") or []
        if u.get("align") != "justify" or len(L) < 3 or _hanging_indent(u):
            continue
        nl = L[:-1]
        last = L[-1]
        body_x0 = L[-2]["x0"]
        max_x1 = max(l["x1"] for l in nl)
        mid = (body_x0 + max_x1) / 2
        if (last["x0"] > body_x0 + 6.0
                and (last["x1"] - last["x0"]) < (max_x1 - body_x0) - 8.0
                and abs((last["x0"] + last["x1"]) / 2 - mid) <= 4.0):
            u["last_align"] = "center"

    # C) Promove unidades de 2+ linhas marcadas como left dentro de coluna fortemente justificada.
    strong_just = []
    for v in units:
        L = v.get("lines") or []
        if v.get("align") != "justify" or len(L) < 3 or max(l.get("size") or 0 for l in L) >= 14:
            continue
        nl = L[:-1]
        base_x0 = nl[1]["x0"] if len(nl) >= 2 else nl[0]["x0"]
        same = [l for l in nl if abs(l["x0"] - base_x0) <= 22 and (l["x1"] - l["x0"]) > 80]
        if len(same) < 2:
            continue
        sx1 = [l["x1"] for l in same]
        mx1 = max(sx1)
        if all(mx1 - x <= 3.0 for x in sx1) and sum(1 for x in sx1 if mx1 - x <= 1.2) >= max(1, 0.5 * len(same)):
            strong_just.append((min(l["x0"] for l in same), mx1, v["key"].split("|")[0]))

    for u in units:
        L = u.get("lines") or []
        if u.get("align") != "left" or len(L) < 2 or max(l.get("size") or 0 for l in L) >= 14 or leader_unit(u):
            continue
        cs = [(l["x0"] + l["x1"]) / 2 for l in L]
        if max(cs) - min(cs) < 2.0 and abs(L[0]["x0"] - L[-1]["x0"]) > 1.0:
            continue
        if len(L) >= 3 and max(l["x0"] for l in L[1:]) - min(l["x0"] for l in L[1:]) > 4.0:
            continue
        if abs(L[0]["x0"] - L[1]["x0"]) > 22:
            continue
        ref_x0 = min(L[0]["x0"], L[1]["x0"])
        fam0 = u["key"].split("|")[0]
        peers = [mx for bx, mx, fm in strong_just if fm == fam0 and abs(bx - ref_x0) <= 22]
        if not peers:
            continue
        col_multi = [
            v for v in units
            if len(v.get("lines") or []) >= 3
            and max(l.get("size") or 0 for l in v["lines"]) < 14
            and v["key"].split("|")[0] == fam0
            and abs(min(v["lines"][0]["x0"], v["lines"][1]["x0"]) - ref_x0) <= 22
        ]
        if len(peers) < 0.5 * max(1, len(col_multi)):
            continue
        colr = statistics.median(peers)
        if all(abs(l["x1"] - colr) <= 3.0 and (l["x1"] - l["x0"]) > 80 for l in L[:-1]):
            u["align"] = "justify"
    # C2) Introdução larga de 2 linhas acima de tabela (ex.: largura cheia >280 pt sem pares de 3+ linhas).
    for u in units:
        L = u.get("lines") or []
        if u.get("align") != "left" or len(L) != 2 or max(l.get("size") or 0 for l in L) >= 14 or leader_unit(u):
            continue
        w0 = L[0]["x1"] - L[0]["x0"]
        w1 = L[1]["x1"] - L[1]["x0"]
        if w0 > 280 and w1 > 0.85 * w0 and abs(L[0]["x0"] - L[1]["x0"]) <= 2.5:
            u["align"] = "justify"

    # D) Detecta última linha aberta/contínua encostada na margem direita (ex.: continua na coluna/página seguinte).
    just_lines = [
        (m, v["key"].split("|")[0])
        for v in units
        if v.get("align") == "justify"
        for m in (v.get("lines") or [])
        if (m["x1"] - m["x0"]) > 80
    ]
    for u in units:
        u.pop("justify_last", None)
        L = u.get("lines") or []
        if u.get("align") != "justify" or u.get("last_align") == "center" or not L:
            continue
        last = L[-1]
        if (last["x1"] - last["x0"]) <= 80:
            continue
        same_col = [l["x1"] for l in L[:-1] if abs(l["x0"] - last["x0"]) <= 25 and (l["x1"] - l["x0"]) > 80]
        if same_col:
            col_r = max(same_col)
        else:
            fam0 = u["key"].split("|")[0]
            peer_r = [m["x1"] for m, fm in just_lines if fm == fam0 and abs(m["x0"] - last["x0"]) <= 25]
            col_r = max(peer_r) if peer_r else None
        if col_r is None or last["x1"] < col_r - 3.5:
            continue
        pt_plain = plain_unit_text(u).rstrip()
        if pt_plain and not pt_plain.endswith(TERM):
            u["justify_last"] = True

    # E) Tab stop de marcador Unicode (ex.: "•\t" com recuo deslocado).
    for u in units:
        u.pop("bullet_tab", None)
        L = u.get("lines") or []
        if u.get("bullet") or not L:
            continue
        l0 = L[0]
        raw0 = (l0.get("raw") or "").lstrip()
        bbs = l0.get("bboxes") or []
        if raw0.startswith(UNICODE_BULLETS) and len(bbs) >= 2:
            tab_w = round(bbs[1][0] - l0["x0"], 2)
            if 6.0 <= tab_w <= 30.0:
                u["bullet_tab"] = tab_w
    # Herda tab stop em linhas cujo raw veio só com "•\t" (sem segundo bbox na extração).
    for u in units:
        if u.get("bullet") or u.get("bullet_tab") or not u.get("lines"):
            continue
        l0 = u["lines"][0]
        raw0 = (l0.get("raw") or "").lstrip()
        if raw0.startswith(UNICODE_BULLETS):
            peers = [
                v["bullet_tab"]
                for v in units
                if v is not u and v.get("bullet_tab") and v.get("lines")
                and abs(v["lines"][0]["x0"] - l0["x0"]) <= 4.0
            ]
            if peers:
                u["bullet_tab"] = statistics.median(peers)

    # F) Política de hifenização por unidade segundo o estilo do parágrafo EN.
    def _hyph_rate(align_name):
        multi = [
            v for v in units
            if v.get("align") == align_name
            and len(v.get("lines") or []) >= 2
            and max(l.get("size") or 0 for l in v["lines"]) < 14
        ]
        if not multi:
            return 0.0
        return sum(1 for v in multi if unit_en_hyph(v)) / len(multi)

    just_rate = _hyph_rate("justify")
    left_rate = _hyph_rate("left")
    for u in units:
        L = u.get("lines") or []
        if max((l.get("size") or 0 for l in L), default=0) >= 14:
            u["hyph_mode"] = "off"
        elif u.get("align") in ("center", "right") or leader_unit(u):
            u["hyph_mode"] = "emergency"
        elif u.get("align") == "justify":
            u["hyph_mode"] = "full" if (unit_en_hyph(u) or just_rate >= 0.25) else "emergency"
        else:
            u["hyph_mode"] = "full" if (unit_en_hyph(u) or left_rate >= 0.30) else "emergency"

def _pack_chars(ch_list, suffix_hyphen=False):
    out = []
    for ch, k in ch_list:
        if out and out[-1][1] == k:
            out[-1][0] += ch
        else:
            out.append([ch, k])
    if suffix_hyphen and out:
        out[-1][0] += "-"
    return out

def hyph_split(word, meas, avail):
    """Tenta quebrar a palavra (composta, estilizada ou com pontuação) para caber em avail."""
    if any(t in meas.icons for t, _ in word):
        return None
    chars = [(ch, k) for t, k in word for ch in t]
    txt = "".join(ch for ch, _ in chars)
    core_m = re.match(r"^([^\wÀ-ÿ]*)([A-Za-zÀ-ÿ]+(?:-[A-Za-zÀ-ÿ]+)*)([^\wÀ-ÿ]*)$", txt)
    if not core_m or len(core_m.group(2)) < 5:
        return None
    pre_len = len(core_m.group(1))
    core = core_m.group(2)
    cands = []
    for hm in re.finditer(r"-", core):
        pos = hm.start()
        if pos >= 2 and len(core) - (pos + 1) >= 2:
            cands.append((pre_len + pos + 1, False))
    seg_off = 0
    for seg in core.split("-"):
        if len(seg) >= 5:
            for a, b in dic.iterate(seg.lower()):
                if len(a) >= 2 and len(b) >= 3 and not (a[-1] == "a" and b[0] == "a"):
                    cands.append((pre_len + seg_off + len(a), True))
        seg_off += len(seg) + 1
    best = None
    best_w = -1.0
    for idx, add_h in sorted(set(cands)):
        left_w = _pack_chars(chars[:idx], suffix_hyphen=add_h)
        right_w = _pack_chars(chars[idx:], suffix_hyphen=False)
        if not left_w or not right_w:
            continue
        lw = meas.word_w(left_w)
        if lw <= avail + 0.15 and lw > best_w:
            best = (left_w, right_w)
            best_w = lw
    return best

def _page_gutters(pno):
    if not GUTTERS:
        return None
    if isinstance(GUTTERS, list):
        return sorted(GUTTERS)
    ps = str(pno)
    pages = GUTTERS.get("pages") or {}
    if ps in pages:
        return sorted(pages[ps])
    key = "even" if (pno is not None and pno % 2 == 0) else "odd"
    if key in GUTTERS:
        return sorted(GUTTERS[key])
    return None

def _col_bounds(x0, x1, gutters, page_w):
    if not gutters:
        return None
    if any(x0 < g - 15 and x1 > g + 15 for g in gutters):
        return (MARGIN, page_w - MARGIN)
    cx = (x0 + x1) / 2
    left_g, right_g = None, None
    for g in gutters:
        if cx < g:
            right_g = g
            break
        left_g = g
    cL = max(MARGIN, left_g + 4) if left_g is not None else MARGIN
    cR = min(page_w - MARGIN, right_g - 4) if right_g is not None else page_w - MARGIN
    return (cL, cR)

def _split_vrule_icon_units(units, trans):
    """Divide unidades de 1 linha onde [[icon:N]] é na verdade um filete vertical de tabela."""
    out = []
    new_trans = dict(trans)
    for u in units:
        if len(u.get("lines") or []) != 1:
            out.append(u); continue
        l = u["lines"][0]
        icons = l.get("icons") or {}
        if len(icons) != 1:
            out.append(u); continue
        marker, info = next(iter(icons.items()))
        bb = info.get("bbox")
        if not bb or (bb[2] - bb[0]) > 2.0 or (bb[3] - bb[1]) < 10.0:
            out.append(u); continue
        src_txt = u.get("text") or ""
        pt_txt = new_trans.get(u["uid"])
        if pt_txt is None or src_txt.count(marker) != 1 or pt_txt.count(marker) != 1:
            out.append(u); continue
        sl, sr = (p.strip() for p in src_txt.split(marker, 1))
        pl, pr = (p.strip() for p in pt_txt.split(marker, 1))
        if not (sl and sr and pl and pr):
            out.append(u); continue
        y0, y1 = l["bboxes"][0][1], l["bboxes"][0][3]
        for suf, sx0, sx1, stxt, ptxt in (
            ("_L", l["x0"], bb[0] - 1.0, sl, pl),
            ("_R", bb[2] + 1.0, l["x1"], sr, pr),
        ):
            v = dict(u)
            v["uid"] = u["uid"] + suf
            v["text"] = stxt
            v["lines"] = [{
                "x0": sx0, "tx0": sx0, "x1": sx1, "base": l["base"],
                "size": l["size"], "raw": stxt, "icons": {},
                "lgap": l.get("lgap", 0.0),
                "bboxes": [[sx0, y0, sx1, y1]],
            }]
            new_trans[v["uid"]] = ptxt
            out.append(v)
    return out, new_trans

def _page_grid_lines(page):
    """Extrai filetes verticais e horizontais da grade vetorial da página."""
    vlines, hlines = [], []
    for d in page.get_drawings():
        r = d["rect"]
        if r.width <= 2.5 and r.height >= 8:
            vlines.append((r.x0, r.x1, r.y0, r.y1))
        elif r.height <= 2.5 and r.width >= 18:
            hlines.append((r.x0, r.x1, r.y0, r.y1))
        else:
            for it in d["items"]:
                if it[0] == "l":
                    p1, p2 = it[1], it[2]
                    if abs(p1.x - p2.x) <= 1.5 and abs(p1.y - p2.y) >= 8:
                        vlines.append((min(p1.x, p2.x), max(p1.x, p2.x), min(p1.y, p2.y), max(p1.y, p2.y)))
                    elif abs(p1.y - p2.y) <= 1.5 and abs(p1.x - p2.x) >= 18:
                        hlines.append((min(p1.x, p2.x), max(p1.x, p2.x), min(p1.y, p2.y), max(p1.y, p2.y)))
                elif it[0] == "re":
                    rr = it[1]
                    if rr.contains(page.rect) or rr.width < 18 or rr.height < 8:
                        continue
                    if d.get("color") is not None:
                        vlines.append((rr.x0, rr.x0, rr.y0, rr.y1))
                        vlines.append((rr.x1, rr.x1, rr.y0, rr.y1))
                        hlines.append((rr.x0, rr.x1, rr.y0, rr.y0))
                        hlines.append((rr.x0, rr.x1, rr.y1, rr.y1))
                    elif rr.height <= 120:
                        hlines.append((rr.x0, rr.x1, rr.y0, rr.y0))
                        hlines.append((rr.x0, rr.x1, rr.y1, rr.y1))
    return vlines, hlines

def _enclosing_vcell(l, vlines, page_w):
    if not vlines:
        return (None, None)
    y_mid = l["base"] - 0.3 * l["size"]
    lefts = [v[1] for v in vlines if v[2] - 2 <= y_mid <= v[3] + 2 and v[1] <= l["x0"] + 2]
    rights = [v[0] for v in vlines if v[2] - 2 <= y_mid <= v[3] + 2 and v[0] >= l["x1"] - 2]
    if not lefts or not rights:
        return (None, None)
    vl, vr = max(lefts), min(rights)
    if vr - vl >= page_w * 0.85 or vr - vl <= 4:
        return (None, None)
    return (vl, vr)

def _enclosing_hcell(l, hlines, page_h):
    if not hlines:
        return (None, None)
    x0, x1 = l["x0"], l["x1"]
    y_mid = l["base"] - 0.3 * l["size"]
    min_ov = min(6.0, max(1.0, (x1 - x0) * 0.5))
    tops = [h[3] for h in hlines if (min(h[1], x1) - max(h[0], x0)) > min_ov and h[3] <= y_mid]
    bots = [h[2] for h in hlines if (min(h[1], x1) - max(h[0], x0)) > min_ov and h[2] >= l["base"] - 0.5]
    if not tops or not bots:
        return (None, None)
    ht, hb = max(tops), min(bots)
    if hb - ht >= page_h * 0.45 or hb - ht <= 4:
        return (None, None)
    return (ht, hb)

def _crosses_hline(a, b, hlines):
    if not hlines:
        return False
    # Salto de coluna (rodapé → topo da próxima coluna) não atravessa filete de tabela.
    if abs(b["left"] - a["left"]) > 40 and b["base"] < a["base"] - 50:
        return False
    y_lo, y_hi = min(a["base"], b["base"]) + 1.0, max(a["base"], b["base"]) - 1.0
    if y_lo >= y_hi:
        return False
    x_lo, x_hi = min(a["left"], b["left"]), max(a["right"], b["right"])
    for hx0, hx1, hy0, hy1 in hlines:
        hy = (hy0 + hy1) / 2
        if y_lo < hy < y_hi and (min(hx1, x_hi) - max(hx0, x_lo)) > 4.0:
            return True
    return False

def _page_badges(page):
    """Detecta círculos numerados sobrepostos (ex.: legendas 1–10 da ficha p004)."""
    badges = []
    for d in page.get_drawings():
        r = d["rect"]
        if (18 <= r.width <= 35 and 18 <= r.height <= 35 and abs(r.width - r.height) < 3
                and d.get("fill") is not None and d.get("color") is not None):
            badges.append(r)
    return badges

# ---------- geometria das vagas ----------
def build_slots(units, page_w, vlines=None, badges=None):
    normalize_paragraph_styles(units, vlines=vlines, page_w=page_w)
    pno = int(units[0]["uid"][1:4]) if units and re.match(r"^p\d{3}", units[0].get("uid", "")) else None
    gutters = _page_gutters(pno)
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
        groups = []
        for s in mine:
            for grp in groups:
                if abs(s["left"] - grp[0]["left"]) < 45:
                    grp.append(s)
                    break
            else:
                groups.append([s])
        for grp in groups:
            if len(grp) < 2:
                continue
            wide = max(s["right"] for s in grp)
            if gutters is not None:
                cb_g = _col_bounds(grp[0]["left"], wide, gutters, page_w)
                if cb_g is not None:
                    wide = min(wide, cb_g[1])
            for s in grp:
                s["right"] = max(s["right"], wide) if gutters is None else wide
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
        max_nr = max(near_rights)
        if max_nr - min(near_rights) > 24:
            near_full = [r for r in near_rights if r >= max_nr - 24]
            if len(near_full) < 2 or "#" not in u["uid"] or u.get("align") not in ("left", "justify"):
                continue
            s["right"] = max(near_full + [s["right"]])
            continue
        s["right"] = max(near_rights + [s["right"]])
    if gutters is not None:
        all_lines_units = [(m, v) for v in units for m in v["lines"]]
        for ui, u in enumerate(units):
            if "#" not in u["uid"] or len(u["lines"]) != 1 or leader_unit(u):
                continue
            l = u["lines"][0]
            if vlines and _enclosing_vcell(l, vlines, page_w)[0] is not None:
                continue
            if any(v is not u and abs(m["base"] - l["base"]) < 2.0 and m["x0"] > l["x1"] + 2.0 for m, v in all_lines_units):
                continue
            cb = _col_bounds(l["x0"], l["x1"], gutters, page_w)
            if cb is None:
                continue
            s = next(t for t in slots if t["u"] == ui)
            col_r = max((m["x1"] for m, _ in all_lines_units if abs(m["x0"] - l["x0"]) < 30 and m["x1"] <= cb[1] + 1), default=cb[1])
            new_r = max(s["right"], min(cb[1], col_r))
            if new_r > s["right"]:
                s["right"] = new_r
                if u["align"] == "justify" and not u.get("justify_last"):
                    u["align"] = "left"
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
        _cols = _column_left_clusters(units)
        _ux0 = min(l["x0"] for l in u["lines"])
        _on_col = any(abs(_ux0 - c) <= 4 for c in _cols) or sum(1 for v in units if v.get("lines") and abs(v["lines"][0]["x0"] - _ux0) <= 2.0) >= 4
        col_axis = column_center_axis(u, units, page_w)
        wants_center = (u["align"] == "center"
                        or (not _on_col and page_centered(u["lines"], page_w))
                        or col_axis is not None)
        if wants_center and (
            u.get("bullet_tab")
            or (gutters is not None and (u.get("pt") or "").lstrip().startswith(('<s k="s31">•</s>', "•")))
        ):
            wants_center = False
            u["align"] = "left"
        if wants_center and "#" in u["uid"] and u["align"] == "left" and len(u["lines"]) == 1:
            l0 = u["lines"][0]
            if any(v.get("bullet_tab") and v.get("lines") and abs(v["lines"][0]["x0"] + v["bullet_tab"] - l0["x0"]) <= 3.0
                   for v in units if v is not u):
                wants_center = False
        if wants_center and gutters is not None and len(u["lines"]) == 1:
            l0 = u["lines"][0]
            cb0 = _col_bounds(l0["x0"], l0["x1"], gutters, page_w)
            if cb0 is not None and abs(l0["x0"] - cb0[0]) <= 6.0 and (cb0[1] - l0["x1"]) > 60:
                wants_center = False
                u["align"] = "left"
        if wants_center and vlines:
            l0 = u["lines"][0]
            vl0, vr0 = _enclosing_vcell(l0, vlines, page_w)
            if vl0 is not None:
                cx0 = (l0["x0"] + l0["x1"]) / 2
                lpad = l0["x0"] - vl0
                rpad = vr0 - l0["x1"]
                if lpad <= 8.0 and (rpad - lpad > 6.0 or abs(cx0 - (vl0 + vr0) / 2) > 6.0):
                    wants_center = False
                    u["align"] = "left"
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
                cb = _col_bounds(l["x0"], l["x1"], gutters, page_w)
                if cb is not None:
                    cL, cR = cb
                    room = max(w * 0.5, min(axis - cL, cR - axis))
                else:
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
        lim = max([l["x1"] + 0.35 * w] + near) if near else l["x1"] + 0.5 * w
        cx = (l["x0"] + l["x1"]) / 2
        cb = _col_bounds(l["x0"], l["x1"], gutters, page_w)
        if cb is not None and not _on_col and not u.get("bullet_tab"):
            # Coluna estreita centrada (ex.: Name/DC em tabela): ≥3 rótulos 1-linha
            # compartilham o mesmo eixo cx com x0 distintos e coluna vizinha à direita.
            col_peers = [m for m, v in allL if v is not u and len(v["lines"]) == 1
                         and abs((m["x0"] + m["x1"]) / 2 - cx) <= 2.5
                         and abs(m["base"] - l["base"]) < 360]
            if len(col_peers) >= 2 and (max([l["x0"]] + [m["x0"] for m in col_peers]) - min([l["x0"]] + [m["x0"] for m in col_peers])) >= 2.0:
                p_x0 = min([l["x0"]] + [m["x0"] for m in col_peers])
                p_x1 = max([l["x1"]] + [m["x1"] for m in col_peers])
                p_y0 = min([l["base"]] + [m["base"] for m in col_peers]) - 20
                p_y1 = max([l["base"]] + [m["base"] for m in col_peers]) + 20
                right_nbrs = [m["x0"] for m, v in allL if v is not u and m["x0"] > p_x1 + 2
                              and p_y0 <= m["base"] <= p_y1 and abs((m["x0"] + m["x1"]) / 2 - cx) > 15]
                left_nbrs = [m["x1"] for m, v in allL if v is not u and m["x1"] < p_x0 - 2
                             and p_y0 <= m["base"] <= p_y1 and abs((m["x0"] + m["x1"]) / 2 - cx) > 15]
                lim_r = min([cb[1]] + [x - 3 for x in right_nbrs])
                lim_l = max([cb[0]] + [x + 3 for x in left_nbrs])
                half = max(w * 0.5, min(cx - lim_l, lim_r - cx))
                if half >= w * 0.5 + 4:
                    u["align"] = "center"
                    s["left"] = cx - half
                    s["right"] = cx + half
                    continue
        if cb is not None:
            lim = min(lim, cb[1])
        elif l["x0"] < page_w * 0.45 and l["x1"] < page_w * 0.50:
            lim = min(lim, page_w * 0.488)
        else:
            lim = min(lim, page_w - 30)
        mates = [m for m, v in allL if v is not u and v.get("pt") != "" and abs(m["base"] - l["base"]) < 1.5]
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
                if l["x1"] > cap + 1:
                    cap = max(cap, l["x1"])
            else:
                col_end = cb[1] if cb is not None else (308 if l["x0"] < 300 else page_w - MARGIN)
                cap = max(s["right"], lim, l["x0"] + max(w * 1.8, 52), min(col_end, l["x0"] + 70))
            s["left"] = l["x0"]
            s["right"] = max(l["x0"] + 8, min(cap, page_w - MARGIN))
            continue
        if mates:
            s["right"] = max(s["right"], lim)
            continue
        if gutters is not None and l.get("size", 0) >= 24 and not mates and not _on_col and _enclosing_vcell(l, vlines, page_w)[0] is None:
            u["align"] = "center"
            half = max(w * 0.5, min(cx - MARGIN, page_w - MARGIN - cx))
            s["left"] = cx - half
            s["right"] = cx + half
        elif abs(cx - page_w / 2) < 12 and w < page_w * 0.55 and not _on_col:
            u["align"] = "center"
            half = max(w * 0.75, 0.5 * w + 40)
            s["left"] = max(MARGIN, page_w / 2 - half)
            s["right"] = min(page_w - MARGIN, page_w / 2 + half)
        elif l.get("size", 0) >= 14 and l["x0"] > page_w * 0.6 and l["x1"] > page_w - 110:
            u["align"] = "center"
            if cb is not None:
                half_max = max(w * 0.5, min(cx - cb[0], cb[1] - cx))
            else:
                half_max = max(w * 0.5, min(cx - MARGIN, page_w - MARGIN - cx))
            half = min(half_max, w * 0.5 + max(w * 0.5, 40))
            s["left"] = cx - half; s["right"] = cx + half
        else:
            s["right"] = max(s["right"], lim)
    if vlines:
        for ui, u in enumerate(units):
            if leader_unit(u):
                continue
            u_slots = [t for t in slots if t["u"] == ui]
            for l, s in zip(u["lines"], u_slots):
                vl, vr = _enclosing_vcell(l, vlines, page_w)
                if vl is None:
                    continue
                en_w = l["x1"] - l["x0"]
                base_pad = 3.0 if (vr - vl) >= 85.0 else 2.0
                pad = base_pad if (vr - vl) >= en_w + 2 * base_pad else max(0.8, (vr - vl - en_w) / 2)
                cell_l, cell_r = vl + pad, vr - pad
                lp, rp = l["x0"] - vl, vr - l["x1"]
                is_cell_centered = (
                    u["align"] == "center"
                    or (len(u["lines"]) == 1
                        and (
                            (abs(((l["x0"] + l["x1"]) / 2) - (vl + vr) / 2) <= 3.5
                             and lp >= 2.5
                             and rp >= 2.5
                             and (en_w < 0.85 * (vr - vl) or lp > 10.0))
                            or (abs(lp - rp) <= 1.1 and lp >= 4.2 and rp >= 4.2)
                            or ((vr - vl) <= 55.0
                                and len(u["text"].split()) <= 2
                                and abs(((l["x0"] + l["x1"]) / 2) - (vl + vr) / 2) <= 1.5
                                and lp >= 1.5
                                and rp >= 1.5)
                        ))
                )
                if is_cell_centered:
                    u["align"] = "center"
                    s["left"] = cell_l
                    s["right"] = cell_r
                else:
                    s["left"] = max(s["left"], cell_l)
                    s["right"] = min(max(s["right"], l["x1"]), cell_r)
                    if s["left"] + 8 >= s["right"]:
                        s["left"], s["right"] = cell_l, cell_r
    if badges:
        for ui, u in enumerate(units):
            if len(u.get("lines") or []) != 1:
                continue
            l = u["lines"][0]
            s = next(t for t in slots if t["u"] == ui)
            top_y, bot_y = l["base"] - 0.8 * l["size"], l["base"] + 0.25 * l["size"]
            for b in badges:
                if b.y1 > top_y and b.y0 < bot_y and l["x1"] < b.x0 + 1.0 and s["right"] > b.x0 - 2.0 and b.x0 > s["left"] + 16:
                    s["right"] = min(s["right"], b.x0 - 2.0)
                    if u["align"] == "center":
                        # Mantém centrado dentro da área visível livre do círculo
                        pass
    if gutters is not None:
        for ui, u in enumerate(units):
            if len(u.get("lines") or []) != 1:
                continue
            l = u["lines"][0]
            sz = l.get("size", 0)
            if sz < 24:
                continue
            s = next(t for t in slots if t["u"] == ui)
            right_hdrs = [
                m["x0"] for v in units if v is not u for m in v["lines"]
                if m["x0"] > l["x1"] + 20 and l["base"] - 0.8 * sz <= m["base"] <= l["base"] + 0.3 * sz
            ]
            if right_hdrs:
                s["right"] = min(s["right"], min(right_hdrs) - 18.0)
    # Re-sincroniza hyph_mode se build_slots promoveu a unidade para center/right.
    for u in units:
        if max((l.get("size") or 0 for l in (u.get("lines") or [])), default=0) >= 14:
            u["hyph_mode"] = "off"
        elif u.get("align") in ("center", "right") or leader_unit(u):
            u["hyph_mode"] = "emergency"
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

def add_extension(slots, units, occ, page_h, vlines=None, hlines=None):
    """Acrescenta linhas virtuais abaixo do fim de um bloco quando há folga.

    Prosa de coluna: evita vão estrutural (>1.6×pitch). Célula de tabela densa:
    usa a folga da faixa **acima do filete** (e do próximo item); última linha
    até o filete/ornamento inferior — nunca atravessar a linha da grade.
    """
    out = []
    occ = list(occ)
    page_w = max((s["right"] for s in slots), default=0) + MARGIN
    for i, s in enumerate(slots):
        out.append(s)
        nxt = slots[i + 1] if i + 1 < len(slots) else None
        u = units[s["u"]] if s["u"] is not None else None
        if u is None or u.get("pt") is None or u.get("framed"):
            continue
        size = u["lines"][0]["size"]
        p = u.get("pitch") or size * 1.4
        if nxt is not None and nxt["u"] is None and nxt.get("after") == s["u"]:
            continue
        if nxt is not None and nxt["u"] == s["u"]:
            continue
        if nxt is not None and nxt["u"] is not None and same_family(units[nxt["u"]]["key"], u["key"]) and linked(s, nxt, p, False, hlines):
            continue
        above_ink = max(l["base"] - bb[1] for l in u["lines"] for bb in l["bboxes"])
        below_ink = max(bb[3] - l["base"] for l in u["lines"] for bb in l["bboxes"])
        # Wrap interno em célula de tabela (ex.: Estado de Morte, Família de Artesãos, Saque)
        if vlines and hlines and len(u["lines"]) == 1:
            l0 = u["lines"][0]
            vl, vr = _enclosing_vcell(l0, vlines, page_w)
            ht, hb = _enclosing_hcell(l0, hlines, page_h)
            plain_pt = scrub_controls(re.sub(r"<[^>]+>", "", u["pt"] or "")).strip()
            single_word_fits = False
            if len(plain_pt.split()) == 1:
                w86 = font_for(u["key"]).text_length(plain_pt, size * 0.86)
                single_word_fits = w86 <= (s["right"] - s["left"]) + 0.3
            is_paren_sub = plain_pt.startswith("(") and plain_pt.endswith(")") and len(plain_pt.split()) >= 2
            p_wrap = min(p, size * (0.96 if is_paren_sub else 1.15))
            if not single_word_fits and vl is not None and ht is not None and (hb - ht) >= 1.85 * p_wrap:
                above_sibs = [
                    (v, m)
                    for v in units if v is not u and v.get("pt") != ""
                    for m in v["lines"]
                    if min(m["x1"], vr) - max(m["x0"], vl) > 2.0
                    and ht + 0.5 < m["base"] < s["base"] - 1.0
                ]
                # Se for sub-rótulo entre parênteses (ex.: (Costelas Quebradas)) e houver 1 cabeçalho
                # acima com folga até a linha superior da célula, desloca o cabeçalho para cima.
                shifted_sib_base = None
                if is_paren_sub and len(above_sibs) == 1 and (hb - ht) >= 3.0 * size:
                    sib_u, sib_m = above_sibs[0]
                    sib_sz = sib_m["size"]
                    sib_above = sib_sz * 0.72
                    sib_below = sib_sz * 0.18
                    if sib_u.get("pt") is not None and (sib_m["base"] - ht) >= 1.3 * size:
                        sib_target = max(ht + sib_above + 1.2, min(sib_m["base"], (ht + hb) / 2 - p_wrap))
                        for idx_out in range(len(out) - 1, -1, -1):
                            if out[idx_out].get("u") is not None and units[out[idx_out]["u"]] is sib_u:
                                out[idx_out] = dict(out[idx_out], base=sib_target, cell_wrap=True)
                                sib_u["cell_centered"] = True
                                shifted_sib_base = sib_target
                                above_sibs = [(sib_u, dict(sib_m, base=sib_target, bboxes=[[bb[0], sib_target - sib_above, bb[2], sib_target + sib_below] for bb in sib_m["bboxes"]]))]
                                break
                cell_below = [
                    m["base"] - (m["base"] - min(bb[1] for bb in m["bboxes"])) - 0.5
                    for v in units if v is not u and v.get("pt") != ""
                    for m in v["lines"]
                    if min(m["x1"], vr) - max(m["x0"], vl) > 2.0
                    and s["base"] + 1.0 < m["base"] < hb - 0.5
                ]
                cell_above = [
                    m["base"] + (max(bb[3] for bb in m["bboxes"]) - m["base"]) + 0.5
                    for _, m in above_sibs
                ]
                hb_eff = min([hb] + cell_below)
                ht_eff = max([ht] + cell_above)
                same_band_other = any(
                    v is not u and v.get("pt") != ""
                    and any(
                        min(m["x1"], vr) - max(m["x0"], vl) > 2.0
                        and abs(m["base"] - s["base"]) <= 1.0
                        for m in v["lines"]
                    )
                    for v in units
                )
                eff_above_ink = size * 0.72 if is_paren_sub else above_ink
                eff_below_ink = size * 0.18 if is_paren_sub else below_ink
                if not same_band_other and (hb_eff - ht_eff) >= 1.85 * p_wrap:
                    # Só permite subir se não houver vizinho logo acima bloqueando
                    cell_top_base = ht_eff + eff_above_ink + (0.6 if is_paren_sub else 0.8)
                    usable = (hb_eff - eff_below_ink - (0.6 if is_paren_sub else 0.8)) - cell_top_base
                    n_extra = min(2, int((usable + 0.8) / p_wrap))
                    if n_extra >= 1:
                        total_slots = 1 + n_extra
                        top_ok = s["base"]
                        if top_ok + n_extra * p_wrap > hb_eff - eff_below_ink - (0.6 if is_paren_sub else 0.8):
                            top_ok = max(cell_top_base, hb_eff - eff_below_ink - (0.6 if is_paren_sub else 0.8) - n_extra * p_wrap)
                        if shifted_sib_base is not None:
                            top_ok = max(cell_top_base, min(top_ok, shifted_sib_base + max(p_wrap * 1.12, sib_sz * 1.05)))
                        top_ok = max(top_ok, cell_top_base)
                        s_virt0 = dict(s)
                        s_virt0["base"] = top_ok
                        s_virt0["cell_wrap"] = True
                        out[-1] = s_virt0
                        for k in range(1, total_slots):
                            out.append({"u": None, "after": s["u"], "fam": u["key"],
                                        "left": s["left"], "right": s["right"],
                                        "base": top_ok + k * p_wrap, "full": False, "cell_wrap": True})
                        continue
        table_band = compact_table_cell(u, units)
        below = [l["base"] for v in units if v is not u for l in v["lines"]
                 if l["x1"] > s["left"] and l["x0"] < s["right"] and l["base"] > s["base"] + 2]
        base = s["base"]
        limit = page_h - BOTTOM
        if hlines:
            hl_below = [h[2] for h in hlines
                        if h[2] > s["base"] + 1 and (min(h[1], s["right"]) - max(h[0], s["left"])) > 4.0]
            if hl_below:
                limit = min(limit, min(hl_below) - below_ink - 0.5)
        if table_band:
            slot_w = max(1.0, s["right"] - s["left"])
            seps = [o.y0 for o in occ
                    if o.height <= 2.5 and o.width >= 0.6 * slot_w
                    and o.y0 > s["base"] + 1 and o.x1 > s["left"] and o.x0 < s["right"]]
            if seps:
                limit = min(limit, min(seps) - below_ink - 0.15)
            if below and (min(below) - s["base"]) <= 5.5 * p:
                limit = min(limit, min(below) - 0.55 * p)
            extra = 3
        else:
            edge = min((o.y0 for o in occ if s["base"] + below_ink + 0.5 < o.y0 and o.x1 > s["left"] and o.x0 < s["right"]),
                       default=limit)
            if edge < limit - 0.5 * p:
                limit = min(limit, edge - 0.45 * p)
            if below:
                gap = min(below) - s["base"]
                if gap <= 1.6 * p:
                    limit = min(limit, min(below) - 0.5 * p)
                else:
                    limit = min(limit, min(below) - above_ink - 0.5 * p)
            free_lines = int((limit - (s["base"] + below_ink)) / max(p, 1.0))
            if free_lines < 1:
                continue
            extra = min(4 if not below else 2, free_lines)
        prev_base = s["base"]
        for _ in range(extra):
            base += p
            r = pymupdf.Rect(s["left"], max(base - above_ink, prev_base + below_ink + 0.5), s["right"], base + below_ink)
            if r.y1 > limit - 0.1 or extension_blocked(r, occ, table_band):
                break
            out.append({"u": None, "after": s["u"], "fam": u["key"], "left": s["left"],
                        "right": s["right"], "base": base, "full": False})
            occ.append(r)
            prev_base = base
    return out

def linked(a, b, pitch, jump=True, hlines=None):
    if hlines and _crosses_hline(a, b, hlines):
        return False
    if a.get("u") is None and b.get("u") is not None and "after" in a:
        if b["u"] != a["after"]:
            return False
        return jump
    d = b["base"] - a["base"]
    if a.get("u") is not None and a.get("u") == b.get("u"):
        if 0.5 * pitch <= d <= 1.6 * pitch and (abs(b["left"] - a["left"]) < 150 or min(a["right"], b["right"]) > max(a["left"], b["left"])):
            return True
    if 0.5 * pitch <= d <= 1.6 * pitch and abs(b["left"] - a["left"]) < 40: return True
    if jump and abs(d) > pitch and abs(b["left"] - a["left"]) > 40: return True
    return False

def prose(u):
    return (u.get("pt") is not None and not u["bullet"] and u["align"] in ("left", "justify")
            and (len(u["lines"]) > 1 or u["lines"][0]["raw"].rstrip().endswith((".", "!", "?", "…"))))

def can_lend(a, b, hlines=None):
    same_style_group = (
        a["key"] == b["key"]
        or (same_family(a["key"], b["key"])
            and abs(a["lines"][0]["size"] - b["lines"][0]["size"]) < 0.5
            and a["key"].split("|")[-1] == b["key"].split("|")[-1])
    )
    if (a.get("framed") or b.get("framed") or not same_style_group
            or a.get("pt") is None or b.get("pt") is None
            or "#" in a["uid"] or "#" in b["uid"]
            or leader_unit(a) or leader_unit(b)
            or irregular_widths(a) or irregular_widths(b)
            or irregular_lefts(a) or irregular_lefts(b)):
        return False
    if hlines:
        sa = {"left": a["lines"][-1]["x0"], "right": a["lines"][-1]["x1"], "base": a["lines"][-1]["base"]}
        sb = {"left": b["lines"][0]["x0"], "right": b["lines"][0]["x1"], "base": b["lines"][0]["base"]}
        if _crosses_hline(sa, sb, hlines):
            return False
    if a["bullet"] and b["bullet"]:
        return abs(a["hang"] - b["hang"]) < 1 and abs(a["lines"][0]["x0"] - b["lines"][0]["x0"]) < 3
    return prose(a) and prose(b)


def flow_start(sl, pos, anchor, units, ui, pitch, hlines=None):
    i = max(pos, anchor)
    while i > pos:
        prev, dest = sl[i-1], sl[anchor]
        if (prev["u"] is None or not can_lend(units[prev["u"]], units[ui], hlines)
                or abs(sl[i]["base"] - prev["base"] - pitch) > 0.6
                or abs(dest["left"] - prev["left"]) > 3):
            break
        i -= 1
    return i

def compact_line_bases(lines, pitch, hlines=None, units=None):
    for i in range(1, len(lines)):
        a, b = lines[i - 1], lines[i]
        if leader_unit(a["u"]) or leader_unit(b["u"]):
            continue
        if a["u"].get("framed") or b["u"].get("framed"):
            continue
        if b["u"] is not a["u"] and max((l.get("size") or 0 for l in b["u"]["lines"]), default=0) >= 13:
            continue
        if abs(a["slot"]["left"] - b["slot"]["left"]) > 15:
            continue
        rights = [ln["slot"]["right"] - ln["slot"]["left"] for ln in (a, b)]
        if max(rights) - min(rights) > 24:
            continue
        gap = b["slot"]["base"] - a["slot"]["base"]
        if not (1.2 * pitch < gap <= 3.5 * pitch):
            continue
        if hlines:
            if _crosses_hline(a["slot"], b["slot"], hlines):
                continue
            if b["u"] is not a["u"]:
                en_gap = b["u"]["lines"][0]["base"] - a["u"]["lines"][-1]["base"]
                if gap <= en_gap + 0.5:
                    continue
            if units:
                y_lo, y_hi = a["slot"]["base"] + 1.0, b["slot"]["base"] - 1.0
                x_lo, x_hi = min(a["slot"]["left"], b["slot"]["left"]), max(a["slot"]["right"], b["slot"]["right"])
                if any(
                    v.get("pt") is None and any(
                        y_lo < m["base"] < y_hi and m["x1"] > x_lo and m["x0"] < x_hi
                        for m in v["lines"]
                    )
                    for v in units
                ):
                    continue
        dy = gap - pitch
        left0 = b["slot"]["left"]
        for j in range(i, len(lines)):
            if abs(lines[j]["slot"]["left"] - left0) > 15:
                break
            if leader_unit(lines[j]["u"]):
                break
            if hlines and j > i and _crosses_hline(lines[j - 1]["slot"], lines[j]["slot"], hlines):
                break
            s = dict(lines[j]["slot"])
            s["base"] -= dy
            lines[j]["slot"] = s

def center_short_display(lines):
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
        u["cell_centered"] = True
        for ln in lns:
            s = dict(ln["slot"])
            s["base"] += dy
            ln["slot"] = s

def center_cell_blocks(lines, vlines, hlines, units, page_w, page_h):
    if not (vlines and hlines):
        return
    groups = {}
    for ln in lines:
        groups.setdefault(ln["u"]["uid"], []).append(ln)
    for lns in groups.values():
        u = lns[0]["u"]
        if len(u.get("lines") or []) != 1:
            continue
        l0 = u["lines"][0]
        vl, vr = _enclosing_vcell(l0, vlines, page_w)
        ht, hb = _enclosing_hcell(l0, hlines, page_h)
        if vl is None or ht is None:
            continue
        has_blanked_sib = any(
            v is not u and v.get("pt") == ""
            and any(
                min(m["x1"], vr) - max(m["x0"], vl) > 2.0
                and ht + 0.5 < m["base"] < hb - 0.5
                for m in v["lines"]
            )
            for v in units
        )
        other_active = any(
            v is not u and v.get("pt") != ""
            and any(
                min(m["x1"], vr) - max(m["x0"], vl) > 2.0
                and ht + 0.5 < m["base"] < hb - 0.5
                for m in v["lines"]
            )
            for v in units
        )
        if len(lns) == 1 and not has_blanked_sib:
            if not u.get("cell_centered") and lns[0]["slot"].get("cell_wrap") and abs(lns[0]["slot"]["base"] - l0["base"]) > 0.25:
                s = dict(lns[0]["slot"])
                s["base"] = l0["base"]
                lns[0]["slot"] = s
            continue
        if other_active:
            continue
        above_ink = l0["base"] - min(bb[1] for bb in l0["bboxes"])
        below_ink = max(bb[3] for bb in l0["bboxes"]) - l0["base"]
        sc = lns[0]["meas"].s
        top_y = min(ln["slot"]["base"] for ln in lns) - above_ink * sc
        bot_y = max(ln["slot"]["base"] for ln in lns) + below_ink * sc
        dy = (ht + hb) / 2 - (top_y + bot_y) / 2
        if top_y + dy < ht + 0.6:
            dy = (ht + 0.6) - top_y
        if bot_y + dy > hb - 0.6:
            dy = (hb - 0.6) - bot_y
        if abs(dy) < 0.25:
            continue
        u["cell_centered"] = True
        for ln in lns:
            s = dict(ln["slot"])
            s["base"] += dy
            ln["slot"] = s

MICRO_TIERS = (
    (1.00,  0.000),
    (0.90, -0.006),
    (0.84, -0.012),
    (0.78, -0.018),
    (0.74, -0.024),
)

def _layout_unit(units, ui, sl, anchor_ui, start, scale, pitch, anyjump, hlines, ws_fac, tr_em, force_hyph=False):
    u = units[ui]
    unit_sc = key_is_smallcaps(u["key"])
    if u.get("letter_space") is not None or (
        u.get("track", 0) > 0 and max(l.get("size") or 0 for l in u["lines"]) >= 14
    ):
        ws_fac, tr_em = 1.0, 0.0
    meas = Meas(scale, u.get("track", 0) * scale, unit_sc, u.get("icons"),
                u.get("letter_space"), u.get("word_space"), ws_fac=ws_fac, tr_em=tr_em)
    ws, gap_kinds = words(u["pt"], u["key"], caps=unit_sc)
    is_leader = leader_unit(u)
    hyph_mode = "full" if force_hyph else u.get("hyph_mode", "full")
    i = start
    first = True
    u_out = []
    while ws:
        if i >= len(sl): return None, i
        if i > start and not linked(sl[i - 1], sl[i], pitch, anyjump or sl[i]["u"] == ui, hlines): return None, i
        s = sl[i]
        owner = s["u"] if s["u"] is not None else s["after"]
        if owner != ui and (is_leader or s["u"] is None or not can_lend(u, units[owner], hlines)):
            return None, i
        off = (u["indent"] if first else 0) + (u["hang"] if (u["bullet"] and not first) else 0)
        if u["bullet"] and first: off = u["hang"]
        avail = s["right"] - s["left"] - off
        if owner != ui:
            avail = max(avail, sl[anchor_ui]["right"] - sl[anchor_ui]["left"] - off)
        lead_bullet = None
        line_x = s["left"] + off
        line_avail = avail
        if first and u.get("bullet_tab") and ws and "".join(t for t, _ in ws[0]) in UNICODE_BULLETS:
            lead_bullet = (ws.pop(0), line_x)
            if gap_kinds:
                gap_kinds.pop(0)
            line_x += u["bullet_tab"]
            line_avail -= u["bullet_tab"]
        if is_leader:
            parts = leader_parts(u["pt"])
            if parts:
                title, num = parts
                tw = meas.piece_w(title, u["key"])
                nw = meas.piece_w(num, u["key"])
                gap = line_avail - tw - nw
                if gap < meas.space_w(u["key"]) * 0.5:
                    return None, i
                line = [[[title, u["key"]]], [[num, u["key"]]]]
                wsum = tw + nw
                slot = s
                u_out.append({"slot": slot, "u": u, "words": line, "gaps": ["letter"],
                              "x": line_x, "avail": line_avail,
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
            sp = meas.gap_w(u["key"], gkind) * (0.8 if (u["align"] == "justify" and gkind == "letter" and ws_fac == 1.0) else 1) if line else 0
            if wsum + sp + ww <= line_avail + 0.3:
                if line:
                    line_gaps.append(gkind)
                    if gap_kinds: gap_kinds.pop(0)
                line.append(w); wsum += sp + ww; ws.pop(0)
            else:
                h = None
                allow_hyph = (hyph_mode == "full") or (hyph_mode == "emergency" and not line and ww > line_avail + 0.3)
                if allow_hyph and max(l.get("size") or 0 for l in u["lines"]) < 14:
                    h = hyph_split(w, meas, line_avail - wsum - sp)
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
            slot["right"] = max(s["right"], sl[anchor_ui]["right"])
            slot["left"] = sl[anchor_ui]["left"]
            line_x = slot["left"] + off + (u["bullet_tab"] if lead_bullet is not None else 0)
        ln_rec = {"slot": slot, "u": u, "words": line, "gaps": line_gaps,
                  "x": line_x, "avail": line_avail,
                  "last": last, "first": first, "meas": meas, "wsum": wsum}
        if lead_bullet is not None:
            ln_rec["lead_bullet"] = (lead_bullet[0], slot["left"] + off)
        u_out.append(ln_rec)
        first = False
        i += 1
    for ln in u_out:
        if ln["wsum"] > ln["avail"] + 1.5: return None, i
    return u_out, i

def layout_flow(units, idxs, slots_all, scale, pitch, anyjump=False, hlines=None, vlines=None, page_w=0, page_h=0):
    sl = [s for s in slots_all if s["u"] in idxs or (s["u"] is None and s.get("after") in idxs)]
    anchor = {}
    last_own = {}
    for idx_s, s in enumerate(sl):
        if s["u"] is not None:
            anchor.setdefault(s["u"], idx_s)
            last_own[s["u"]] = idx_s
    pos = 0
    out = []
    for ui in idxs:
        u = units[ui]
        if u.get("pt") is None:
            pos = max(pos, anchor[ui] + len(u["lines"])); continue
        if u["pt"] == "":
            pos = max(pos, anchor[ui] + len(u["lines"])); continue
        start = flow_start(sl, pos, anchor[ui], units, ui, pitch, hlines)
        if start >= len(sl): return None
        if start > anchor[ui] and not linked(sl[start - 1], sl[start], pitch, anyjump, hlines):
            return None
        best_res = None
        fallback_res = None
        can_force_hyph = (u.get("hyph_mode") == "emergency" and u.get("align") in ("left", "justify"))
        hyph_passes = (False, True) if can_force_hyph else (False,)
        for f_hyph in hyph_passes:
            for ws_fac, tr_em in MICRO_TIERS:
                u_out, end_i = _layout_unit(units, ui, sl, anchor[ui], start, scale, pitch, anyjump, hlines, ws_fac, tr_em, force_hyph=f_hyph)
                if u_out is not None:
                    if fallback_res is None:
                        fallback_res = (u_out, end_i)
                    if end_i <= last_own[ui] + 1:
                        best_res = (u_out, end_i)
                        break
            if best_res is not None:
                break
        chosen = best_res if best_res is not None else fallback_res
        if chosen is None:
            return None
        out.extend(chosen[0])
        pos = chosen[1]
    compact_line_bases(out, pitch, hlines=hlines, units=units)
    center_short_display(out)
    center_cell_blocks(out, vlines, hlines, units, page_w, page_h)
    return out

def emergency(units, i, slots, pitch, hlines=None, vlines=None, page_w=0, page_h=0):
    """Último recurso: vagas próprias, incluindo apenas extensões já verificadas."""
    for sc in (.70, .65, .60):
        r = layout_flow(units, [i], slots, sc, pitch, hlines=hlines, vlines=vlines, page_w=page_w, page_h=page_h)
        if r is not None: return r
    raise ValueError(f'EMERGENCIA FALHOU {units[i]["uid"]}: texto não cabe nas vagas seguras')


def prepare_list_markers(page, lines):
    first = [ln for ln in lines if ln["first"] and ln["u"]["bullet"]]
    if not first: return
    spans = [s for b in page.get_text("dict", flags=0)["blocks"] for l in b["lines"]
             for s in l["spans"] if s["font"].split("+")[-1].startswith(("ZapfDingbats", "IM_FELL_DW_Pica"))]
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

def pen_ex(ln):
    u, meas, s, wds = ln["u"], ln["meas"], ln["slot"], ln["words"]
    nat = line_nat(ln)
    x, extra, j_tr, n_tr = ln["x"], 0.0, 0.0, 0
    do_justify = (u["align"] == "justify" and len(wds) > 1 and (not ln["last"] or u.get("justify_last")))
    if do_justify:
        z, _ = kparts(u["key"])
        nat_sp = font_for(u["key"]).text_length(" ", z * meas.s)
        deficit = ln["avail"] - nat
        extra = deficit / (len(wds) - 1)
        if extra < 0:
            min_extra = 0.45 * nat_sp - meas.space_w(u["key"])
            if extra < min_extra:
                extra = min_extra
        elif extra > nat_sp * 1.4:
            n_tr = sum(max(0, len(t) - 1) for w in wds for t, _ in w if t not in meas.icons)
            if n_tr > 0:
                j_tr = min(0.025 * z * meas.s, max(0.0, (deficit - (len(wds) - 1) * nat_sp * 1.1) / n_tr))
                extra = (deficit - n_tr * j_tr) / (len(wds) - 1)
            if extra > nat_sp * 5.0 and deficit > ln["avail"] * 0.40:
                extra, j_tr, n_tr = 0.0, 0.0, 0
    elif u["align"] == "justify" and ln["last"] and u.get("last_align") == "center":
        x = (s["left"] + s["right"] - nat) / 2
    elif u["align"] == "center":
        x = (s["left"] + s["right"] - nat) / 2
    elif u["align"] == "right":
        x = s["right"] - nat
    return x, extra, j_tr, x + nat + (len(wds) - 1) * extra + n_tr * j_tr

def pen(ln):
    x, extra, _, x_end = pen_ex(ln)
    return x, extra, x_end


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


def append_piece(tw, f, x, y, t, z, meas, k, wi=0, strokes=None, extra_tr=0.0):
    sp = stroke_for(k) if strokes is not None else None
    ffile = FD + _font_file(k) if sp else None
    tr = meas.eff_tr(k) + extra_tr
    if meas.piece_sc(k):
        zz = z * meas.s * SC_FAKE
        for ci, ch in enumerate(t):
            tw.append((x, y), ch, font=f, fontsize=zz)
            if sp:
                strokes.append((x, y, ch, zz, ffile, sp))
            x += f.text_length(ch, zz)
            if ci < len(t) - 1:
                x += tr
        return x
    if tr:
        for ci, ch in enumerate(t):
            tw.append((x, y), ch, font=f, fontsize=z * meas.s)
            if sp:
                strokes.append((x, y, ch, z * meas.s, ffile, sp))
            x += f.text_length(ch, z * meas.s)
            if ci < len(t) - 1:
                x += tr
        return x
    tw.append((x, y), t, font=f, fontsize=z * meas.s)
    if sp:
        strokes.append((x, y, t, z * meas.s, ffile, sp))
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
    strokes = []
    for ln in lines:
        u, meas, s = ln["u"], ln["meas"], ln["slot"]
        wds = ln["words"]
        if not wds: continue
        if ln.get("leader"):
            draw_leader_line(page, ln, tws)
            continue
        x, extra, j_tr, _ = pen_ex(ln)
        x += ln.get("dx",0)
        y = s["base"]
        if "marker" in ln:
            glyph, bk, bx, by = ln["marker"]
            bz, bcol = kparts(bk)
            tw = tws.setdefault(bcol, pymupdf.TextWriter(page.rect))
            tw.append((bx, by), glyph, font=font_for(bk), fontsize=bz)
        if "lead_bullet" in ln:
            lb_pieces, bx = ln["lead_bullet"]
            bx += ln.get("dx", 0)
            for t, k in lb_pieces:
                if t in meas.icons:
                    inline_art.draw(page, meas.icons[t], bx, y)
                    bx += meas.piece_w(t, k)
                    continue
                z, col = kparts(k)
                f = font_for(k)
                tw = tws.setdefault(col, pymupdf.TextWriter(page.rect))
                bx = append_piece(tw, f, bx, y, t, z, meas, k, 0, strokes, extra_tr=0.0)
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
                x = append_piece(tw, f, x, y, t, z, meas, k, wi, strokes, extra_tr=j_tr)
            if wi < len(wds) - 1:
                x += meas.gap_w(u["key"], gaps[wi] if wi < len(gaps) else "letter") + extra
    if strokes:
        ftags = {}
        for px, py, txt, zz, fpath, spec in strokes:
            if fpath not in ftags:
                tag = f"stk{len(ftags)}"
                page.insert_font(fontname=tag, fontfile=fpath)
                ftags[fpath] = tag
            c = int(spec["color"], 16)
            scol = ((c >> 16) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)
            page.insert_text(
                (px, py), txt, fontsize=zz, fontname=ftags[fpath], color=scol,
                border_width=float(spec.get("width", 0.09)), miter_limit=2, render_mode=1,
            )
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

def _unit_colors(u):
    cols = [kparts(u["key"])[1]]
    for tag in re.findall(r'<s\s+k="([^"]+)"', u.get("text") or ""):
        key = rev.get(tag)
        if key:
            cols.append(kparts(key)[1])
    return cols

def underlines(page, units, changed, icon_boxes):
    """Sublinhados/decorações são traçados finos sob o texto (não fonte). Devolve os traçados
    que ficam sob linhas traduzidas, com a faixa horizontal original, para apagá-los e
    redesenhá-los na largura do texto novo. Traçados de arte inline, bordas de tabela,
    filetes grossos e divisórias brancas ficam de fora."""
    drawings = page.get_drawings()
    page_rect = page.rect
    vsegs, hsegs, filled_rects = [], [], []
    for d in drawings:
        seq = d["seqno"]
        r = d["rect"]
        full_page = r.width >= page_rect.width - 2 and r.height >= page_rect.height - 2
        if d["fill"] is not None and r.width >= 12 and r.height >= 5 and not full_page:
            filled_rects.append(r)
        if d["color"] is not None:
            for it in d["items"]:
                if it[0] == "l":
                    p1, p2 = it[1], it[2]
                    dx, dy = abs(p1.x - p2.x), abs(p1.y - p2.y)
                    if dx <= 1.5 and dy >= 4:
                        vsegs.append((min(p1.y, p2.y), max(p1.y, p2.y), (p1.x + p2.x) / 2, seq))
                    if dy <= 1.5 and dx >= 3:
                        hsegs.append((min(p1.x, p2.x), max(p1.x, p2.x), (p1.y + p2.y) / 2, seq))
                elif it[0] == "re":
                    rr = it[1]
                    if rr.width >= page_rect.width - 2 and rr.height >= page_rect.height - 2:
                        continue
                    if rr.height >= 4:
                        vsegs.append((rr.y0, rr.y1, rr.x0, seq))
                        vsegs.append((rr.y0, rr.y1, rr.x1, seq))
                    if rr.width >= 3:
                        hsegs.append((rr.x0, rr.x1, rr.y0, seq))
                        hsegs.append((rr.x0, rr.x1, rr.y1, seq))
    strokes = []
    for d in drawings:
        if d["fill"] is not None or d["color"] is None or len(d["items"]) != 1 or d["items"][0][0] != "l":
            continue
        col = d["color"]
        dcol3 = (col[0], col[0], col[0]) if len(col) == 1 else col[:3]
        if min(dcol3) >= 0.92:  # branco/quase branco (ex.: espaçador de borda dupla)
            continue
        lw = d["width"] or 0.0
        if lw > 1.2:  # filetes/divisórias grossas
            continue
        p1, p2 = d["items"][0][1], d["items"][0][2]
        if abs(p1.y - p2.y) > 0.6 or abs(p1.x - p2.x) < 3:
            continue
        if any(pymupdf.Rect(b).contains(d["rect"]) for b in icon_boxes):
            continue
        seq = d["seqno"]
        x0, x1 = sorted((p1.x, p2.x))
        y = (p1.y + p2.y) / 2
        if any(x0 - 3.5 <= vx <= x1 + 3.5 and vy0 - 3.5 <= y <= vy1 + 3.5 for vy0, vy1, vx, _ in vsegs):
            continue
        if any(hseq != seq and abs(hy - y) <= 2.5 and (abs(hx1 - x0) <= 3.5 or abs(hx0 - x1) <= 3.5)
               for hx0, hx1, hy, hseq in hsegs):
            continue
        if any(hseq != seq and 0.4 <= abs(hy - y) <= 3.5 and min(x1, hx1) - max(x0, hx0) >= 3.0
               for hx0, hx1, hy, hseq in hsegs):
            continue
        if any((abs(y - fr.y0) <= 2.5 or abs(y - fr.y1) <= 2.5) and min(x1, fr.x1) - max(x0, fr.x0) >= 3.0
               for fr in filled_rects):
            continue
        strokes.append(d)
    out, used = [], set()
    for i in changed:
        u = units[i]
        ucols = _unit_colors(u)
        for l in u["lines"]:
            ext = pymupdf.Rect(l["bboxes"][0])
            for bb in l["bboxes"][1:]: ext |= pymupdf.Rect(bb)
            for d in strokes:
                if d["seqno"] in used: continue
                lw = d["width"] or 0.0
                if lw > max(0.85, 0.09 * l["size"]): continue
                p1, p2 = d["items"][0][1], d["items"][0][2]
                y = (p1.y + p2.y) / 2
                if not (l["base"] - 0.15 * l["size"] <= y <= l["base"] + 0.25 * l["size"]): continue
                x0, x1 = sorted((p1.x, p2.x))
                if x0 < ext.x0 - 1.5 or x1 > ext.x1 + 1.5: continue
                dcol = d["color"]
                dcol3 = (dcol[0], dcol[0], dcol[0]) if len(dcol) == 1 else dcol[:3]
                if not any(max(abs(a - b) for a, b in zip(dcol3, uc)) <= 0.18 for uc in ucols):
                    continue
                used.add(d["seqno"])
                out.append({"unit": u, "seqno": d["seqno"], "base": l["base"], "lx0": ext.x0, "lx1": ext.x1, "x0": x0, "x1": x1, "y": y,
                            "color": dcol, "width": d["width"] or 0.33, "opacity": d.get("stroke_opacity", 1) or 1,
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
        pt = u.get("pt") or ""
        if not is_letterspaced_text(pt):
            continue
        lg, wg = measure_letterspace_gaps(page, u)
        z, _ = kparts(u["key"])
        if lg is None:
            lg = font_for(u["key"]).text_length(" ", z) + max(u.get("track") or 0, 0) * 2
            wg = lg * 2.75
        elif z >= 24 and wg < 0.14 * z:
            lg = max(lg, -0.01 * z)
            wg = max(wg, 0.14 * z)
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
    pno = int(units[0]["uid"][1:4]) if re.match(r"^p\d{3}", units[0].get("uid", "")) else None
    gutters = _page_gutters(pno)
    if gutters is not None:
        units, trans = _split_vrule_icon_units(units, trans)
    vlines, hlines = _page_grid_lines(page) if gutters is not None else (None, None)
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
        u.pop("cell_centered", None)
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
    badges = _page_badges(page) if gutters is not None else None
    original = build_slots(units, page.rect.width, vlines=vlines, badges=badges)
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
    # Títulos de 1 linha com subtítulo entre parênteses (ex.: Conhecimento de Bruxo (...))
    # que teriam de encolher ≤0.77: quebra em 2 linhas se houver folga na coluna abaixo.
    if gutters is not None and vlines is not None:
        all_lines_flat = [(l, v) for v in units for l in v["lines"]]
        extra_wrap_slots = []
        for ui, u in enumerate(units):
            pt = u.get("pt")
            if not pt or len(u["lines"]) != 1 or " (" not in pt or not pt.rstrip().endswith(")"):
                continue
            l0 = u["lines"][0]
            if l0.get("size", 0) < 13:
                continue
            if _enclosing_vcell(l0, vlines, page.rect.width)[0] is not None:
                continue
            mates = [m for m, v in all_lines_flat if v is not u and abs(m["base"] - l0["base"]) < 3.0]
            if mates:
                continue
            s0 = next(t for t in original if t["u"] == ui)
            unit_sc = key_is_smallcaps(u["key"])
            meas_check = Meas(0.80, u.get("track", 0) * 0.80, unit_sc, u.get("icons"),
                              u.get("letter_space"), u.get("word_space"))
            ws_chk, gk_chk = words(pt, u["key"], caps=unit_sc)
            nat_w = sum(meas_check.word_w(w) for w in ws_chk) + sum(meas_check.gap_w(u["key"], g) for g in gk_chk)
            if nat_w <= (s0["right"] - s0["left"]) + 0.5:
                continue
            lead_dy = round(l0["size"] * 0.95, 2)
            col_below_u = [j for j, v in enumerate(units) if j != ui and any(
                m["base"] > l0["base"] + 2.0 and min(m["x1"], s0["right"]) > max(m["x0"], s0["left"])
                for m in v["lines"]
            )]
            if not col_below_u:
                continue
            max_y = max(m["base"] for j in col_below_u for m in units[j]["lines"])
            if max_y + lead_dy > page.rect.height - BOTTOM - 25:
                continue
            # Não empurra se houver filetes horizontais ou tabela logo abaixo na coluna
            if any(h[2] > l0["base"] + 2.0 and h[2] < max_y and min(h[1], s0["right"]) > max(h[0], s0["left"]) for h in (hlines or [])):
                continue
            extra_wrap_slots.append({"u": None, "after": ui, "fam": u["key"],
                                     "left": s0["left"], "right": s0["right"],
                                     "base": s0["base"] + lead_dy, "full": False})
            for j in col_below_u:
                for t in original:
                    if t["u"] == j:
                        t["base"] += lead_dy
                units[j]["cell_centered"] = True
        # Títulos de 1 linha colados acima de tabela (ex.: Exemplos de Modificadores)
        # que teriam de encolher ≤0.78: expande para cima em 2 linhas se houver folga.
        for ui, u in enumerate(units):
            pt = u.get("pt")
            if not pt or len(u["lines"]) != 1 or any(w["after"] == ui for w in extra_wrap_slots):
                continue
            l0 = u["lines"][0]
            sz = l0.get("size", 0)
            if sz < 13 or _enclosing_vcell(l0, vlines, page.rect.width)[0] is not None:
                continue
            mates = [m for m, v in all_lines_flat if v is not u and abs(m["base"] - l0["base"]) < 3.0]
            if mates:
                continue
            s0 = next(t for t in original if t["u"] == ui)
            cb_h = _col_bounds(l0["x0"], l0["x1"], gutters, page.rect.width)
            w_avail = (s0["right"] - s0["left"])
            if cb_h is not None and u["align"] == "center":
                w_avail = max(w_avail, cb_h[1] - cb_h[0])
            unit_sc = key_is_smallcaps(u["key"])
            meas_check = Meas(0.78, u.get("track", 0) * 0.78, unit_sc, u.get("icons"),
                              u.get("letter_space"), u.get("word_space"))
            ws_chk, gk_chk = words(pt, u["key"], caps=unit_sc)
            nat_w = sum(meas_check.word_w(w) for w in ws_chk) + sum(meas_check.gap_w(u["key"], g) for g in gk_chk)
            if nat_w <= w_avail + 0.5:
                continue
            hl_below = [h[2] for h in (hlines or []) if 0 < h[2] - l0["base"] <= 10.0
                        and min(h[1], s0["right"]) > max(h[0], s0["left"])]
            if not hl_below:
                continue
            if l0["base"] - sz * 1.9 < 58.0:
                continue
            if any(v is not u and l0["base"] - 2.3 * sz <= m["base"] < l0["base"] - 1.0
                   and min(m["x1"], s0["right"]) > max(m["x0"], s0["left"])
                   for m, v in all_lines_flat):
                continue
            if cb_h is not None and u["align"] == "center":
                s0["left"], s0["right"] = cb_h[0], cb_h[1]
            lead_up = round(sz * 0.96, 2)
            orig_base = l0["base"]
            s0["base"] = orig_base - lead_up
            u["cell_centered"] = True
            extra_wrap_slots.append({"u": None, "after": ui, "fam": u["key"],
                                     "left": s0["left"], "right": s0["right"],
                                     "base": orig_base, "full": False})
        if extra_wrap_slots:
            for ws_new in extra_wrap_slots:
                idx_pos = max(k for k, t in enumerate(original) if t["u"] == ws_new["after"])
                original.insert(idx_pos + 1, ws_new)
    slots = add_extension(original, units, occ, page.rect.height, vlines=vlines, hlines=hlines)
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
            if (segs
                    and linked(lastsl[segs[-1][-1]], first[i], pitch, False, hlines)
                    and can_lend(units[segs[-1][-1]], units[i], hlines)):
                segs[-1].append(i)
            else:
                segs.append([i])
        SC = (1, .98, .96, .94, .92, .90, .88, .86, .84, .82, .80, .77, .74, .70)

        def fit(group, sc, anyjump=False):
            # Prosa: vagas originais antes da extensão (não antecipar a coluna
            # seguinte). Célula de tabela: preferir a faixa estendida na mesma
            # escala — senão a escada SC encolhe a última linha sem usar a banda.
            table = any(compact_table_cell(units[i], units) for i in group)
            has_cell_wrap = bool(vlines and hlines and any(
                s_.get("cell_wrap") and (s_.get("u") in group or s_.get("after") in group)
                for s_ in slots
            ))
            pools = (slots, original) if (table or has_cell_wrap) else (original, slots)
            for pool in pools:
                result = layout_flow(units, group, pool, sc, pitch, anyjump=anyjump,
                                     hlines=hlines, vlines=vlines,
                                     page_w=page.rect.width, page_h=page.rect.height)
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
        if worst < 0.94 and len(seg_res) > 1 and gutters is None:
            for sc in SC:
                if sc <= worst: break
                r = fit(fl, sc, anyjump=True)
                if r is not None: whole = (r, sc); break
        if whole:
            page_lines.extend(whole[0])
            fl_lines = sum(len(units[i]["lines"]) for i in fl if units[i].get("pt"))
            if whole[1] < 0.95 or (whole[1] < 0.99 and fl_lines >= 2):
                report.append((page.number + 1, units[fl[0]]["uid"], f"escala {whole[1]:.2f} (fluxo)"))
            continue
        for seg, res, used in seg_res:
            if res is None:
                used = 0.70; res = []
                for i in seg:
                    if units[i]["pt"] is not None:
                        res.extend(emergency(units, i, slots, pitch, hlines=hlines, vlines=vlines,
                                             page_w=page.rect.width, page_h=page.rect.height))
                report.append((page.number + 1, units[seg[0]]["uid"], "NÃO COUBE"))
            else:
                seg_lines = sum(len(units[i]["lines"]) for i in seg if units[i].get("pt"))
                if used < 0.95 or (used < 0.99 and seg_lines >= 2):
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
    doc = pymupdf.open(SRC)
    try:
        if a != 1 or b != len(doc):
            doc.select(list(range(a - 1, b)))
        for pg in doc:
            for lnk in list(pg.get_links()):
                pg.delete_link(lnk)
        report = []
        for pno in range(a, b + 1):
            units = json.load(open(f"{W}/data/p{pno:03d}.json", encoding="utf-8"))
            tr = load_trans(pno)
            render_page(doc[pno - a], split_units(units, tr, page_w=doc[pno - a].rect.width), tr, report)
        doc.save(out, garbage=3, deflate=True)
    finally:
        doc.close()
    for r in report: print(*r)
