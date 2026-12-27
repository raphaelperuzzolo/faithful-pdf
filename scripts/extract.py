"""Extrai parágrafos (unidades) por página, guardando cada linha original como 'vaga'.
Uso: extract.py PRIMEIRA ULTIMA [--quiet] [--export-source]
Grava data/pNNN.json e imprime 'uid: texto' para tradução.
Com --export-source, também grava source/pNNN.txt com as unidades de cada página."""
import sys, json, os, re, statistics
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from conf import SRC, DATA, SOURCE, FAMILIES, KEEP, GUTTERS
import inline_art

os.makedirs(DATA, exist_ok=True)
STYLES_F = os.path.join(DATA, "styles.json")
styles = json.load(open(STYLES_F, encoding="utf-8")) if os.path.exists(STYLES_F) else {}

TERM = tuple(".!?:…”\"’)")
UNICODE_BULLETS = ("•", "▪", "▸", "◆", "♦")

def fname(s): return s["font"].split("+")[-1]

def snap(sz):
    for t in (round(sz * 2) / 2, round(sz * 4) / 4):
        if abs(sz - t) <= 0.12: return t
    return round(sz, 2)

def skey(s): return f'{fname(s)}|{snap(s["size"])}|{s["color"]:06x}'

def sid(k):
    if k not in styles: styles[k] = f"s{len(styles)}"
    return styles[k]

def fam(f):
    for p in FAMILIES:
        if f.startswith(p): return p
    return f

def same_family(k1, k2):
    f1, z1, c1 = k1.split("|"); f2, z2, c2 = k2.split("|")
    return fam(f1) == fam(f2) and c1 == c2 and abs(float(z1) - float(z2)) < 0.6

def same_style(k1, k2):
    f1, z1, c1 = k1.split("|"); f2, z2, c2 = k2.split("|")
    return f1 == f2 and c1 == c2 and abs(float(z1) - float(z2)) <= 0.07 * float(z1)

def is_bullet_span(s): return fname(s).startswith("ZapfDingbats")

def _page_gutters(pno, width):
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

def page_lines(page, pno=None):
    d = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    paths = inline_art.paths_with_bounds(page)
    claimed = set()
    lines = []
    for bi, b in enumerate(d["blocks"]):
        if b["type"] != 0: continue
        for l in b["lines"]:
            if abs(l["dir"][1]) > 0.01 or l["dir"][0] < 0: continue
            spans = [s for s in l["spans"] if s["chars"]]
            for s in spans:
                s["text"] = "".join(c["c"] for c in s["chars"])
            vis_sp = [s for s in spans if s["text"].strip()]
            if not vis_sp: continue
            if all(fname(s).startswith(KEEP) for s in vis_sp): continue
            spans = [s for s in spans if not fname(s).startswith(KEEP)]
            if paths:
                inline_art.find_gaps(spans, paths, claimed)
            # divide a linha onde houver um vão grande (ex.: dois títulos lado a lado)
            groups, g = [], []
            for s_ in spans:
                gap = s_["bbox"][0] - max(t["bbox"][2] for t in g) if g else 0
                gtxt = "".join(t["text"] for t in g).strip()
                small = len(gtxt) <= 22 and len(s_["text"].strip()) <= 22 and not any(is_bullet_span(t) for t in g)
                if g and not s_.get("icon_before") and s_["text"].strip() and gtxt and ((gap > 5 and small) or gap > 25):
                    groups.append(g); g = []
                g.append(s_)
            if g: groups.append(g)
            if len(groups) > 1:
                for g in groups:
                    vs = [s_ for s_ in g if s_["text"].strip()]
                    if not vs: continue
                    x0 = min(s_["bbox"][0] for s_ in vs); x1 = max(s_["bbox"][2] for s_ in vs)
                    y0 = min(s_["bbox"][1] for s_ in vs); y1 = max(s_["bbox"][3] for s_ in vs)
                    lines.append({"block": (bi, x0), "spans": g, "base": vs[0]["origin"][1], "x0": x0, "x1": x1,
                                  "bboxes": [[x0, y0, x1, y1]]})
                continue
            base = vis_sp[0]["origin"][1]
            # junta pedaços da mesma linha visual
            if lines and lines[-1]["block"] == bi and abs(lines[-1]["base"] - base) < 1.0 \
               and l["bbox"][0] >= lines[-1]["x1"] - 3 and (l["bbox"][0] - lines[-1]["x1"] < 5 or
                   (l["bbox"][0] - lines[-1]["x1"] < 25 and (len(lines[-1]["raw0"]) > 22 or lines[-1]["raw0"] in ("♦", "•")))):
                L = lines[-1]; L["spans"] += spans; L["x1"] = max(L["x1"], l["bbox"][2])
                L["bboxes"].append(list(l["bbox"])); continue
            vx0 = min(s_["bbox"][0] for s_ in vis_sp); vx1 = max(s_["bbox"][2] for s_ in vis_sp)
            lines.append({"block": bi, "spans": spans, "base": base, "x0": vx0, "x1": vx1, "raw0": "".join(s_["text"] for s_ in spans).strip(),
                          "bboxes": [list(l["bbox"])]})
    for L in lines:
        if paths and len(L["bboxes"]) > 1:  # pieces reunited on the same visual line
            inline_art.find_gaps(L["spans"], paths, claimed)
        cnt = {}
        for s in L["spans"]:
            if s["text"].strip() and not is_bullet_span(s):
                k = skey(s); cnt[k] = cnt.get(k, 0) + len(s["text"])
        L["k"] = max(cnt, key=cnt.get) if cnt else skey(L["spans"][0])
        L["bullet"] = is_bullet_span(next(s for s in L["spans"] if s["text"].strip()))
        txt = [s for s in L["spans"] if s["text"].strip() and not is_bullet_span(s)]
        L["tx0"] = txt[0]["bbox"][0] if txt else L["x0"]
        L["raw"] = "".join(s["text"] for s in L["spans"])
        raw_l = L["raw"].lstrip()
        L["list_start"] = (not L["bullet"]) and raw_l.startswith(UNICODE_BULLETS) and len(raw_l) > 1 and (raw_l[1].isspace() or len(L["bboxes"]) >= 2)
        L["btext"] = L["bboxes"][1][0] if (L["list_start"] and len(L["bboxes"]) >= 2 and 6.0 <= L["bboxes"][1][0] - L["x0"] <= 30.0) else L["tx0"]
        L["size"] = snap(max(s["size"] for s in L["spans"] if s["text"].strip()))
        # folga visual entre glifos (não depende da métrica da fonte substituta).
        # Caixas que se sobrepõem (Aniron etc.) → lgap=0 (sem tracking extra).
        chars = [c for s in L["spans"] if not is_bullet_span(s) for c in s.get("chars", [])]
        letter_pairs = 0
        gaps = []
        for a, b in zip(chars, chars[1:]):
            if not (a.get("c") or "").strip() or not (b.get("c") or "").strip():
                continue
            letter_pairs += 1
            g = b["bbox"][0] - a["bbox"][2]
            if 0 <= g < L["size"] * 0.45:
                gaps.append(g)
        if len(gaps) >= 2:
            L["lgap"] = round(statistics.median(gaps), 4)
        elif letter_pairs >= 2:
            L["lgap"] = 0.0
        # Letterspace com vão de palavra maior (THE··LAND): grava 2 espaços no raw.
        ink = [c for c in chars if (c.get("c") or "").strip()]
        lb_prefix = ""
        if L["list_start"] and ink and ink[0]["c"] in UNICODE_BULLETS:
            lb_prefix = ink[0]["c"] + "  "
            ink = ink[1:]
        if len(ink) >= 4 and L["size"] >= 12:
            spans = [ink[i + 1]["bbox"][0] - ink[i]["bbox"][2] for i in range(len(ink) - 1)]
            if spans:
                med = statistics.median(spans)
                thr = max(med * 1.7, med + 4)
                if any(sp > thr for sp in spans) and sum(1 for sp in spans if sp <= thr) >= 2:
                    parts = [ink[0]["c"]]
                    for i, sp in enumerate(spans):
                        parts.append("  " if sp > thr else " ")
                        parts.append(ink[i + 1]["c"])
                    L["raw"] = lb_prefix + "".join(parts)
                    L["wgap"] = round(statistics.median([sp for sp in spans if sp > thr]), 4)
    gutters = _page_gutters(pno, page.rect.width)
    if gutters is None:
        cx = page.rect.width / 2
        def spanning(L): return L["x0"] < cx - 20 and L["x1"] > cx + 20
        sp = sorted([L for L in lines if spanning(L)], key=lambda L: L["base"])
        rest = [L for L in lines if not spanning(L)]
        ordered, prev_y = [], -1e9
        bounds = [L["base"] for L in sp] + [1e9]
        si = 0
        for bnd in bounds:
            band = [L for L in rest if prev_y < L["base"] <= bnd]
            for col in (0, 1):
                ordered += sorted([L for L in band if (L["x0"] + L["x1"]) / 2 >= cx] if col else
                                  [L for L in band if (L["x0"] + L["x1"]) / 2 < cx], key=lambda L: (L["base"], L["x0"]))
            if si < len(sp): ordered.append(sp[si]); si += 1
            prev_y = bnd
        return ordered
    def spanning(L):
        return any(L["x0"] < g - 15 and L["x1"] > g + 15 for g in gutters)
    def col_of(L):
        c = (L["x0"] + L["x1"]) / 2
        for ci, g in enumerate(gutters):
            if c < g:
                return ci
        return len(gutters)
    sp = sorted([L for L in lines if spanning(L)], key=lambda L: (L["base"], L["x0"]))
    rest = [L for L in lines if not spanning(L)]
    ordered, prev_y = [], -1e9
    bounds = [L["base"] for L in sp] + [1e9]
    si = 0
    for bnd in bounds:
        band = [L for L in rest if prev_y < L["base"] <= bnd]
        for col in range(len(gutters) + 1):
            ordered += sorted([L for L in band if col_of(L) == col], key=lambda L: (L["base"], L["x0"]))
        if si < len(sp): ordered.append(sp[si]); si += 1
        prev_y = bnd
    return ordered

def process(page, pno):
    lines = page_lines(page, pno)
    # passo de linha típico por estilo
    bystyle = {}
    for a, b in zip(lines, lines[1:]):
        if a["k"] == b["k"] and 0 < b["base"] - a["base"] < 3 * a["size"] and abs(a["x0"] - b["x0"]) < 30:
            bystyle.setdefault(a["k"], []).append(round(b["base"] - a["base"], 2))
    pitch = {k: statistics.median(v) for k, v in bystyle.items()}
    for L in lines:
        L["colr"] = max([m["x1"] for m in lines if abs(m["x0"] - L["x0"]) < 20 and abs(m["base"] - L["base"]) < 250] + [L["x1"]])
    def is_full(u):
        l_ = u["lines"][-1]
        return l_["x1"] >= l_["colr"] - 3 and l_["colr"] - l_["x0"] > 60
    units, last_by_class = [], {}
    prev = None
    for i, L in enumerate(lines):
        k = L["k"]
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        cur = units[-1] if units else None
        start = True
        if cur is not None and same_family(cur["k"], k):
            P = cur["lines"][-1]
            p = pitch.get(k, L["size"] * 1.4)
            gap = L["base"] - P["base"]
            column_jump = gap < 0 or abs(L["x0"] - P["x0"]) > 60
            indent = (not column_jump) and L["tx0"] > P["tx0"] + 4 and not cur["bullet"] and not cur.get("list_start") \
                     and (nxt is None or L["tx0"] > nxt["tx0"] + 4 or abs(nxt["base"] - L["base"]) > 3 * p)
            # parágrafo anterior terminou? (linha curta + pontuação)
            prev_short = P["x1"] < max(l["x1"] for l in cur["lines"][-3:]) - 8 if len(cur["lines"]) > 1 else \
                         P["raw"].rstrip().endswith(TERM)
            ended = prev_short and P["raw"].rstrip().endswith(TERM) and not P["raw"].rstrip().endswith(("-", "­"))
            cur_full = is_full(cur)
            disjoint_x = (gap >= -2) and (L["x1"] < P["x0"] - 3 or P["x1"] < L["x0"] - 3)
            if L["bullet"] or L.get("list_start"): start = True
            elif abs(gap) < 1.5: start = True  # lado a lado na mesma linha (rótulos)
            elif GUTTERS and disjoint_x: start = True
            elif column_jump and not cur_full and not cur["bullet"] and not cur.get("list_start"): start = True
            elif cur.get("list_start") and not column_jump and L["tx0"] < cur["btext"] - 4: start = True
            elif (cur["bullet"] or cur.get("list_start")) and not column_jump and abs(L["tx0"] - cur["btext"]) < 3 and gap <= p * 1.3: start = False
            elif (cur["bullet"] or cur.get("list_start")) and column_jump and not ended: start = False
            elif indent: start = True
            elif not column_jump and gap > p * 1.35: start = True
            elif ended and (L["raw"].lstrip()[:1].isupper() or L["raw"].lstrip()[:1] in "“\"("): start = True
            else: start = False
        elif cur is not None and not L["bullet"] and not L.get("list_start"):
            # volta a um estilo interrompido (ex.: texto corrido depois de um quadro ou em outra coluna)
            def is_open(u):
                r = u["lines"][-1]["raw"].rstrip()
                return (not r.endswith(TERM)) or r.endswith((":", "-", "\u00ad"))
            def has_fam(u):
                return any(same_family(skey(sp_), k) for l_ in u["lines"] for sp_ in l_["spans"] if sp_["text"].strip() and not is_bullet_span(sp_))
            def contin(u):
                return u["bullet"] or is_full(u)
            def disjoint_with(u):
                ul = u["lines"][-1]
                return L["base"] >= ul["base"] - 2 and (L["x1"] < ul["x0"] - 3 or ul["x1"] < L["x0"] - 3)
            cands = [u for u in units[-10:] if has_fam(u) and is_open(u) and contin(u) and not (GUTTERS and disjoint_with(u))]
            def dist(u): return abs((u["btext"] if u["bullet"] else u["lines"][-1]["x0"]) - L["x0"])
            U = min(reversed(cands), key=dist) if cands else None
            if U is not None and dist(U) > 40: U = cands[-1]
            if U is not None:
                last = U["lines"][-1]["raw"].rstrip()
                lower = L["raw"].lstrip()[:1].islower()
                cl = cur["lines"][-1]
                above = 0 < L["base"] - cl["base"] < 2.5 * L["size"] and abs(L["x0"] - cl["x0"]) < 60
                fullw = is_full(U)
                # Só cola continuação de frase (minúscula). Título display em
                # outra coluna/y (NOTEWORTHY FOLK + STORIED LOCALES) não é midsent.
                midsent = lower and (last[-1:].isalpha() or last[-1:] in ",;—-\u00ad") \
                          and L["base"] < U["lines"][-1]["base"] - 5 and fullw and not above
                follow = U is cur and 0 < L["base"] - U["lines"][-1]["base"] < 2.2 * L["size"] and \
                         abs(L["x0"] - (U["btext"] if U["bullet"] else U["lines"][-1]["x0"])) < 15
                display = L["size"] >= 14 and len((L.get("raw") or "").strip()) <= 48
                other_display = U["lines"][-1]["size"] >= 14 and len((U["lines"][-1].get("raw") or "").strip()) <= 48
                if display and other_display:
                    pass
                elif lower or midsent or follow:
                    U["lines"].append(L); continue
        if start:
            cur = {"k": k, "lines": [L], "bullet": L["bullet"], "list_start": L.get("list_start", False), "btext": L.get("btext", L["tx0"])}
            units.append(cur)
        else:
            cur["lines"].append(L)
        last_by_class[k] = cur
    out = []
    for ui, u in enumerate(units):
        cnt = {}
        for L in u["lines"]:
            for sp_ in L["spans"]:
                if sp_["text"].strip() and not is_bullet_span(sp_):
                    kk = skey(sp_); cnt[kk] = cnt.get(kk, 0) + len(sp_["text"])
        base_k = max(cnt, key=cnt.get) if cnt else u["k"]
        text = ""
        next_icon = 1
        for L in u["lines"]:
            next_icon += inline_art.mark_line(L, next_icon)
            lt = ""
            for s in L["spans"]:
                if is_bullet_span(s): continue
                t = s["text"]
                kk = skey(s)
                if not same_style(kk, base_k) and t.strip():
                    lead = len(t) - len(t.lstrip()); trail = len(t) - len(t.rstrip())
                    lt += t[:lead] + f'<s k="{sid(kk)}">{t.strip()}</s>' + (t[len(t) - trail:] if trail else "")
                else:
                    lt += t
            if not text:
                text = lt.strip()
            elif text.endswith("­"):
                text = text[:-1] + lt.strip()
            elif text.endswith("-") and not text.endswith(" -"):
                nx = lt.strip()
                text = (text[:-1] if text[-2:-1].islower() and nx[:1].islower() else text) + nx
            else:
                text = text.rstrip() + " " + lt.strip()
        text = text.replace("­", "")
        # Códigos C0 do PDF (ex.: \x03 antes de STRENGTH) não são glifos reais —
        # viram “tofu” no editor. Mantém tab/LF/CR; remove o resto.
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        text = re.sub(r'<s k="s\d+"></s>', "", text)
        # Letterspace: raw já tem 2 espaços na fronteira de palavra — não colapsar.
        _lines = u["lines"]
        if any("wgap" in l for l in _lines) and "<s " not in text:
            text = " ".join(l["raw"].replace("­", "").strip() for l in _lines)
        else:
            kept = text.replace("  ", "\x00")
            text = re.sub(r"\s+", " ", kept).replace("\x00", "  ").strip()
        for _ in range(3):
            text = re.sub(r'<s k="(s\d+)">([^<]*)</s>(\s*)<s k="\1">', r'<s k="\1">\2\3', text)
        # alinhamento e hifenização (preserva estilo de parágrafo original)
        ls = _lines
        has_hyph = False
        for a_l, b_l in zip(ls, ls[1:]):
            ra = (a_l.get("raw") or "").rstrip()
            rb = (b_l.get("raw") or "").lstrip()
            if not ra or not rb:
                continue
            if ra.endswith(("\u00ad", "\u2010")) or (ra.endswith("-") and not ra.endswith(" -") and rb[0].islower()):
                has_hyph = True
                break
        x1max = max(l["x1"] for l in ls)
        align = "left"
        last_align = None
        if len(ls) >= 2:
            cs = [(l["x0"] + l["x1"]) / 2 for l in ls]
            nl = ls[:-1]
            fi = (len(ls) >= 2 and 3.0 < ls[0]["x0"] - ls[1]["x0"] < 45.0)
            hi = (len(ls) >= 2 and 3.0 < ls[1]["x0"] - ls[0]["x0"] < 30.0)
            if (not fi and not hi and max(cs) - min(cs) < 2.5
                    and max(l["x0"] for l in ls) - min(l["x0"] for l in ls) > 3.0
                    and (len(nl) < 2 or max(l["x0"] for l in nl) - min(l["x0"] for l in nl) > 2.0
                         or max(l["x1"] for l in nl) - min(l["x1"] for l in nl) > 3.0)):
                align = "center"
            else:
                full = [l for l in nl if any(abs(l["x1"] - m["x1"]) < 3.0 for m in ls if m is not l)]
                if len(full) >= max(1, 0.6 * len(nl)):
                    align = "justify"
                    if len(ls) >= 3 and not hi:
                        body_x0 = ls[-2]["x0"]
                        max_x1 = max(l["x1"] for l in nl)
                        mid_col = (body_x0 + max_x1) / 2
                        last = ls[-1]
                        if (last["x0"] > body_x0 + 6.0
                                and (last["x1"] - last["x0"]) < (max_x1 - body_x0) - 8.0
                                and abs((last["x0"] + last["x1"]) / 2 - mid_col) <= 4.0):
                            last_align = "center"
        if align == "left":
            cs = [(l["x0"] + l["x1"]) / 2 for l in ls]
            if len(ls) >= 2 and max(cs) - min(cs) < 3 and max(l["x0"] for l in ls) - min(l["x0"] for l in ls) > 4:
                align = "center"
            elif len(ls) >= 2 and max(l["x1"] for l in ls) - min(l["x1"] for l in ls) < 1.5 and \
                    max(l["x0"] for l in ls) - min(l["x0"] for l in ls) > 4:
                align = "right"
            else:
                x0b = min(l["x0"] for l in ls); x1b = max(l["x1"] for l in ls)
                mid = page.rect.width / 2
                ocx = (x0b + x1b) / 2
                if x1b - x0b < page.rect.width * 0.72 and (
                        abs(ocx - mid) <= 10
                        or (any(abs(c - mid) <= 3.5 for c in cs) and abs(ocx - mid) <= 20)):
                    align = "center"
                else:
                    size0 = max(l.get("size") or 0 for l in ls)
                    if size0 >= 14 and len(ls) <= 2:
                        body_left = [ln["x0"] for other in units for ln in other["lines"]
                                     if other is not u and len(other["lines"]) >= 2
                                     and max(x.get("size") or 0 for x in other["lines"]) < 14
                                     and abs(ln["base"] - ls[0]["base"]) < 420
                                     and ((ln["x0"] < mid) == (ocx < mid))]
                        body_right = [ln["x1"] for other in units for ln in other["lines"]
                                      if other is not u and len(other["lines"]) >= 2
                                      and max(x.get("size") or 0 for x in other["lines"]) < 14
                                      and abs(ln["base"] - ls[0]["base"]) < 420
                                      and ((ln["x0"] < mid) == (ocx < mid))
                                      and (ln["x1"] - ln["x0"]) > 80]
                        if body_left and body_right:
                            cmid = (statistics.median(body_left) + statistics.median(body_right)) / 2
                            if abs(ocx - cmid) <= 14 and x0b > statistics.median(body_left) + 6:
                                align = "center"
        rec = {
            "uid": f"p{pno:03d}u{ui:03d}",
            "cls": sid(base_k), "key": base_k,
            "text": text, "bullet": u["bullet"],
            "align": align, "hyph": has_hyph,
            "lines": [{"x0": round(l["x0"], 2), "tx0": round(l["tx0"], 2), "x1": round(l["x1"], 2),
                       "base": round(l["base"], 2), "size": l["size"], "raw": l["raw"].replace("­", ""),
                       **({"icons": l["icons"]} if "icons" in l else {}),
                       **({"lgap": l["lgap"]} if "lgap" in l else {}),
                       **({"wgap": l["wgap"]} if "wgap" in l else {}),
                       "bboxes": [[round(v, 2) for v in bb] for bb in l["bboxes"]]} for l in ls],
        }
        if last_align:
            rec["last_align"] = last_align
        out.append(rec)
    # Pós-passo: unidades de 2+ linhas left dentro de coluna fortemente justificada.
    strong_just = []
    for v in out:
        vl = v["lines"]
        if v["align"] != "justify" or len(vl) < 3 or max(l["size"] for l in vl) >= 14:
            continue
        nl = vl[:-1]
        bx0 = nl[1]["x0"] if len(nl) >= 2 else nl[0]["x0"]
        same = [l for l in nl if abs(l["x0"] - bx0) <= 22 and (l["x1"] - l["x0"]) > 80]
        if len(same) >= 2:
            mx1 = max(l["x1"] for l in same)
            if all(mx1 - l["x1"] <= 3.0 for l in same) and sum(1 for l in same if mx1 - l["x1"] <= 1.2) >= max(1, 0.5 * len(same)):
                strong_just.append((min(l["x0"] for l in same), mx1, v["key"].split("|")[0]))
    for v in out:
        vl = v["lines"]
        if v["align"] != "left" or len(vl) < 2 or max(l["size"] for l in vl) >= 14:
            continue
        cs = [(l["x0"] + l["x1"]) / 2 for l in vl]
        if max(cs) - min(cs) < 2.0 and abs(vl[0]["x0"] - vl[-1]["x0"]) > 1.0:
            continue
        if len(vl) >= 3 and max(l["x0"] for l in vl[1:]) - min(l["x0"] for l in vl[1:]) > 4.0:
            continue
        if abs(vl[0]["x0"] - vl[1]["x0"]) > 22:
            continue
        ref_x0 = min(vl[0]["x0"], vl[1]["x0"])
        fam0 = v["key"].split("|")[0]
        peers = [mx for bx, mx, fm in strong_just if fm == fam0 and abs(bx - ref_x0) <= 22]
        if not peers:
            continue
        col_multi = [o for o in out if len(o["lines"]) >= 3 and max(l["size"] for l in o["lines"]) < 14
                     and o["key"].split("|")[0] == fam0 and abs(min(o["lines"][0]["x0"], o["lines"][1]["x0"]) - ref_x0) <= 22]
        if len(peers) >= 0.5 * max(1, len(col_multi)):
            colr = statistics.median(peers)
            if all(abs(l["x1"] - colr) <= 3.0 and (l["x1"] - l["x0"]) > 80 for l in vl[:-1]):
                v["align"] = "justify"
    return out

if __name__ == "__main__":
    a, b = int(sys.argv[1]), int(sys.argv[2])
    quiet = "--quiet" in sys.argv
    export_source = "--export-source" in sys.argv
    if export_source:
        os.makedirs(SOURCE, exist_ok=True)
    doc = pymupdf.open(SRC)
    for pno in range(a, b + 1):
        units = process(doc[pno - 1], pno)
        json.dump(units, open(os.path.join(DATA, f"p{pno:03d}.json"), "w", encoding="utf-8"), ensure_ascii=False)
        if export_source and units:
            with open(os.path.join(SOURCE, f"p{pno:03d}.txt"), "w", encoding="utf-8") as sf:
                sf.write("".join(f'{u["uid"]}: {u["text"]}\n' for u in units))
        if not quiet:
            print(f"#### PÁGINA {pno}")
            for u in units:
                print(f'{u["uid"]}: {u["text"]}')
    json.dump(styles, open(STYLES_F, "w", encoding="utf-8"), indent=0)
