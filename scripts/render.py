"""Aplica as traduções (trans/pNNN.txt) sobre as páginas originais, refluindo o texto
nas linhas originais (vagas). Uso: render.py PRIMEIRA ULTIMA SAIDA.pdf"""
import sys, json, os, re, glob, statistics
from collections import Counter
import pymupdf, pyphen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import SRC, W, FD, FAMILIES, FONTMAP, DEFAULT_FONT, SMALLCAPS, BULLET_KEY, LANG, MARGIN, BOTTOM
import inline_art
import flow_bands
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
    # título largo com margens simétricas (não confundir com parágrafo justificado)
    if title_like and abs(ocx - mid) <= 8 and abs(x0 - (page_w - x1)) <= 16:
        return True
    if x1 - x0 > page_w * 0.72:
        return False
    if abs(ocx - mid) <= 10 and (title_like or len(lines) == 1):
        return True
    if title_like and any(abs((l["x0"] + l["x1"]) / 2 - mid) <= 3.5 for l in lines) and abs(ocx - mid) <= 20:
        return True
    return False

def split_units(units, trans, page_w=None):
    """unidades com chaves uid#n na tradução são divididas em uma unidade por linha"""
    out = []
    for u in units:
        if any(k.startswith(u["uid"] + "#") for k in trans):
            parent_center = (u.get("align") == "center"
                             or (page_w is not None and page_centered(u["lines"], page_w)))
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

def words(text, base, caps=False):
    ws, cur = [], []
    for t, k in runs(text, base):
        parts = re.split(rf"( |{inline_art.MARKER.pattern})", t)
        for p in parts:
            if p == " ":
                if cur: ws.append(cur); cur = []
            elif p:
                cur.append([p.upper() if caps and not inline_art.MARKER.fullmatch(p) else p, k])
    if cur: ws.append(cur)
    return ws

class Meas:
    def __init__(self, scale, tracking=0.0, smallcaps=False, icons=None):
        self.s = scale; self.tr = tracking; self.sc = smallcaps
        self.icons = icons or {}
    def piece_w(self, t, k):
        if t in self.icons:
            box = self.icons[t]["bbox"]
            return box[2] - box[0] + 2 * inline_art.PAD
        z, _ = kparts(k)
        f = font_for(k)
        ntr = max(0, len(t) - 1)  # tracking só ENTRE caracteres
        if self.sc:
            return sum(f.text_length(ch, z * self.s * (1 if i == 0 or not ch.isalpha() else 0.8)) for i, ch in enumerate(t)) + self.tr * ntr
        return f.text_length(t, z * self.s) + self.tr * ntr
    def word_w(self, w):
        return sum(self.piece_w(t, k) for t, k in w)
    def space_w(self, k):
        z, _ = kparts(k)
        # folga antes e depois do espaço (letra→espaço e espaço→letra)
        return self.tr + font_for(k).text_length(" ", z * self.s) + self.tr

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
    # largura real da coluna: maior x1 entre vagas vizinhas da mesma coluna e do mesmo fluxo
    for i, s in enumerate(slots):
        u = units[s["u"]]
        cand = [t["right"] for t in slots[max(0, i - 8): i + 9]
                if same_family(units[t["u"]]["key"], u["key"]) and -20 <= s["left"] - t["left"] <= 20
                and abs(t["base"] - s["base"]) < 90 and t["right"] > s["left"]]
        if cand:
            s["right"] = max(cand + [s["right"]])
    # títulos / citações: extensão e recentralização
    allL = [(l, v) for v in units for l in v["lines"]]
    for ui, u in enumerate(units):
        if u["align"] == "justify":
            continue
        # Bloco centrado na página (Aniron 1–2 linhas, citações): cada linha gira no eixo.
        if u["align"] == "center" or page_centered(u["lines"], page_w):
            u["align"] = "center"
            mid = page_w / 2
            for l in u["lines"]:
                s = next(t for t in slots if t["u"] == ui and abs(t["base"] - l["base"]) < 0.15)
                cx = (l["x0"] + l["x1"]) / 2
                # eixo da página se o glifo está perto do meio; senão centro da coluna (SUCCESS DIE)
                axis = mid if abs(cx - mid) <= 18 else cx
                w = l["x1"] - l["x0"]
                half = max(w * 0.75, 0.5 * w + 40)
                s["left"] = max(MARGIN, axis - half)
                s["right"] = min(page_w - MARGIN, axis + half)
            continue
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
            # linha de tabela com colunas distantes: alinha à esquerda, sem invadir a próxima coluna
            right_m = [m["x0"] for m in mates if m["x0"] > l["x1"]]
            s["right"] = min(max(s["right"], lim), (min(right_m) - 6) if right_m else 1e9)
            continue
        if mates and dmin < 85:
            # grade de ficha/tabela: no original os rótulos partem do x0 da coluna (não do centro).
            # Recentralizar faz o português curto/longo “dançar” entre linhas.
            u["align"] = "left"
            right_m = [m["x0"] for m in mates if m["x0"] > l["x0"] + 2]
            if right_m:
                cap = min(right_m) - 1
            else:
                # última célula da faixa: abrir espaço útil sem invadir a outra coluna da página
                col_end = 308 if l["x0"] < 300 else page_w - MARGIN
                cap = max(s["right"], lim, l["x0"] + max(w * 1.8, 52), min(col_end, l["x0"] + 70))
            s["left"] = l["x0"]
            s["right"] = max(l["x0"] + 8, min(cap, page_w - MARGIN))
            continue
        if mates:
            # mate só na outra coluna (títulos em paralelo): manter à esquerda e estender
            s["right"] = max(s["right"], lim)
            continue
        if abs(cx - page_w / 2) < 12 and w < page_w * 0.55:
            u["align"] = "center"
            half = max(w * 0.75, 0.5 * w + 40)
            s["left"] = max(MARGIN, page_w / 2 - half)
            s["right"] = min(page_w - MARGIN, page_w / 2 + half)
        elif l["x0"] > page_w * 0.6 and l["x1"] > page_w - 110:
            # cabeçalho em faixa/ornamento: a tradução muda de largura, então não cola num lado.
            # Centraliza no centro do texto original; o vão cresce simetricamente, até a margem.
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

def add_extension(slots, units, occ, page_h):
    """acrescenta até 2 linhas virtuais abaixo do fim de cada coluna de um fluxo, se houver espaço livre.
    Não invade vão estrutural (gap EN > 1.6×pitch até o próximo bloco na coluna — boxes, títulos, arte)."""
    out = []
    occ = list(occ)
    for i, s in enumerate(slots):
        out.append(s)
        nxt = slots[i + 1] if i + 1 < len(slots) else None
        u = units[s["u"]] if s["u"] is not None else None
        if u is None or u.get("pt") is None or u.get("framed"): continue
        size = u["lines"][0]["size"]
        p = u.get("pitch") or size * 1.4
        if nxt is not None and same_family(units[nxt["u"]]["key"], u["key"]) and linked(s, nxt, p, False):
            continue
        below = [l["base"] for v in units if v is not u for l in v["lines"]
                 if l["x1"] > s["left"] and l["x0"] < s["right"] and l["base"] > s["base"] + 2]
        if below:
            gap = min(below) - s["base"]
            if gap > 1.6 * p:
                continue  # vão estrutural: extensão comeria padding de box/título
        base = s["base"]
        limit = page_h - BOTTOM
        # A faixa entre o fim da coluna e a próxima arte também é padding,
        # mesmo que não haja um título extraído na borda do quadro.
        edge = min((o.y0 for o in occ if s["base"] < o.y0 and o.x1 > s["left"] and o.x0 < s["right"]),
                   default=limit)
        if edge < limit - 0.5 * p:
            continue
        limit = min(edge, limit)  # filete do rodapé na borda da mancha, não um bloco interno
        if below:
            limit = min(limit, min(below) - 0.5 * p)
        above_ink = max(l["base"] - bb[1] for l in u["lines"] for bb in l["bboxes"])
        below_ink = max(bb[3] - l["base"] for l in u["lines"] for bb in l["bboxes"])
        for k in range(2):
            base += p
            r = pymupdf.Rect(s["left"], base - above_ink, s["right"], base + below_ink)
            if r.y1 > limit - 0.1 or any(r.intersects(o) for o in occ): break
            out.append({"u": None, "after": s["u"], "fam": u["key"], "left": s["left"], "right": s["right"], "base": base, "full": False})
            occ.append(r)
    return out

def linked(a, b, pitch, jump=True):
    if a.get("u") is None and b.get("u") is not None and "after" in a:
        if b["u"] != a["after"]:
            return False  # linha virtual só liga à continuação do mesmo parágrafo
        return jump
    d = b["base"] - a["base"]
    tol = 60 if (a.get("u") is not None and a.get("u") == b.get("u")) else 40
    if 0.5 * pitch <= d <= 1.6 * pitch and abs(b["left"] - a["left"]) < tol: return True
    if jump and abs(d) > pitch and abs(b["left"] - a["left"]) > 40: return True  # salto de coluna (mesmo parágrafo)
    return False

def prose(u):
    return (u.get("pt") is not None and not u["bullet"] and u["align"] in ("left", "justify")
            and (len(u["lines"]) > 1 or u["lines"][0]["raw"].rstrip().endswith((".", "!", "?", "…"))))

def can_lend(a, b):
    if a.get("framed") or b.get("framed") or a["key"] != b["key"] or a.get("pt") is None or b.get("pt") is None or "#" in a["uid"] or "#" in b["uid"]:
        return False
    # O losango de lista é glifo redesenhado, não imagem fixa.
    if a["bullet"] and b["bullet"]:
        return abs(a["hang"] - b["hang"]) < 1 and abs(a["lines"][0]["x0"] - b["lines"][0]["x0"]) < 3
    # Prosa→lista não empresta a vaga horizontal; a faixa vertical é resolvida
    # depois que todos os estilos já têm sua posição na página.
    return prose(a) and prose(b)


def flow_start(sl, pos, anchor, units, ui, pitch):
    """Recua apenas pelo sufixo de vagas reais livres com a geometria do destino."""
    i = max(pos, anchor)
    while i > pos:
        prev, dest = sl[i-1], sl[anchor]
        if (prev["u"] is None or not can_lend(units[prev["u"]], units[ui])
                or abs(sl[i]["base"] - prev["base"] - pitch) > 0.6
                or abs(dest["left"] - prev["left"]) > 3 or abs(dest["right"] - prev["right"]) > 3):
            break
        i -= 1
    return i

def layout_flow(units, idxs, slots_all, scale, pitch, anyjump=False):
    """Um cursor e um conjunto exclusivo de vagas para este grupo."""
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
        meas = Meas(scale, u.get("track", 0) * scale, u["key"] in SMALLCAPS, u.get("icons"))
        ws = words(u["pt"], u["key"], caps=u["key"] in SMALLCAPS)
        i = start
        first = True
        while ws:
            if i >= len(sl): return None
            if i > start and not linked(sl[i - 1], sl[i], pitch, anyjump or sl[i]["u"] == ui): return None
            s = sl[i]
            owner = s["u"] if s["u"] is not None else s["after"]
            if owner != ui and (s["u"] is None or not can_lend(u, units[owner])):
                return None
            off = (u["indent"] if first else 0) + (u["hang"] if (u["bullet"] and not first) else 0)
            if u["bullet"] and first: off = u["hang"]
            avail = s["right"] - s["left"] - off
            line, wsum = [], 0
            while ws:
                w = ws[0]
                ww = meas.word_w(w)
                sp = meas.space_w(u["key"]) * (0.8 if u["align"] == "justify" else 1) if line else 0
                if wsum + sp + ww <= avail + 0.3:
                    line.append(w); wsum += sp + ww; ws.pop(0)
                else:
                    h = hyph_split(w, meas, avail - wsum - sp)
                    if h:
                        line.append(h[0]); ws[0] = h[1]
                        wsum += sp + meas.word_w(h[0])
                    elif not line:
                        line.append(w); ws.pop(0); wsum = ww  # palavra maior que a linha
                    break
            last = not ws
            out.append({"slot": s, "u": u, "words": line, "x": s["left"] + off, "avail": avail,
                        "last": last, "first": first, "meas": meas, "wsum": wsum})
            first = False
            i += 1
        pos = i
    # sobra texto na última linha? (palavra maior que a vaga)
    for ln in out:
        if ln["wsum"] > ln["avail"] + 1.5: return None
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


def pen(ln):
    u, meas, s, wds = ln["u"], ln["meas"], ln["slot"], ln["words"]
    nat = sum(meas.word_w(w) for w in wds) + (len(wds)-1)*meas.space_w(u["key"])
    x, extra = ln["x"], 0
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


def draw_lines(page, lines):
    tws = {}
    for ln in lines:
        u, meas, s = ln["u"], ln["meas"], ln["slot"]
        wds = ln["words"]
        if not wds: continue
        x, extra, _ = pen(ln)
        x += ln.get("dx",0)
        y = s["base"]
        if "marker" in ln:
            glyph, bk, bx, by = ln["marker"]
            bz, bcol = kparts(bk)
            tw = tws.setdefault(bcol, pymupdf.TextWriter(page.rect))
            tw.append((bx, by), glyph, font=font_for(bk), fontsize=bz)
        for wi, w in enumerate(wds):
            for t, k in w:
                if t in meas.icons:
                    inline_art.draw(page, meas.icons[t], x, y)
                    x += meas.piece_w(t, k)
                    continue
                z, col = kparts(k)
                f = font_for(k)
                tw = tws.setdefault(col, pymupdf.TextWriter(page.rect))
                if meas.sc:
                    for ci, ch in enumerate(t):
                        zz = z * meas.s * (1 if ci == 0 and wi == 0 or not ch.isalpha() else 0.8)
                        if ci == 0 and wi > 0: zz = z * meas.s
                        tw.append((x, y), ch, font=f, fontsize=zz)
                        x += f.text_length(ch, zz)
                        if ci < len(t) - 1: x += meas.tr
                elif meas.tr:
                    for ci, ch in enumerate(t):
                        tw.append((x, y), ch, font=f, fontsize=z * meas.s)
                        x += f.text_length(ch, z * meas.s)
                        if ci < len(t) - 1: x += meas.tr
                else:
                    tw.append((x, y), t, font=f, fontsize=z * meas.s)
                    x += f.text_length(t, z * meas.s)
            x += meas.space_w(u["key"]) + extra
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
    """espaçamento entre letras do original (títulos em faixa, Aniron).

    Prefere `lgap` da extração (folga visual; 0 se caixas se sobrepõem).
    Não use largura_da_vaga − text_length como tracking principal: a vaga
    Aniron de "men" é mais larga que o glifo, e o fallback inventava ~9pt
    — "homens" não cabia nem em emergência.
    """
    if u["align"] == "justify": return 0
    z, _ = kparts(u["key"])
    measured = [l["lgap"] for l in u["lines"] if "lgap" in l]
    if measured:
        t = statistics.median(measured)
        return t if 0.04 * z < t < 0.5 * z else 0
    # fallback só para dados antigos sem lgap; rejeita padding de vaga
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
    return t if 0.04 * z < t < 0.35 * z else 0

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
        u["track"] = tracking_for(u)
        u.pop("keep_marker_to", None)
        u.pop("framed", None)
    if not changed: return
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
            # Mesma escala: testar as vagas do original ANTES de alongar uma
            # coluna. A extensão não deve antecipar texto da coluna seguinte.
            for pool in (original, slots):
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
    doc.insert_pdf(src, from_page=a - 1, to_page=b - 1)
    report = []
    for pno in range(a, b + 1):
        units = json.load(open(f"{W}/data/p{pno:03d}.json", encoding="utf-8"))
        tr = load_trans(pno)
        render_page(doc[pno - a], split_units(units, tr, page_w=doc[pno - a].rect.width), tr, report)
    doc.save(out, garbage=3, deflate=True)
    for r in report: print(*r)
