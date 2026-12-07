"""Small vector symbols in the gap between two printed characters (page coordinates, pt)."""
import re
import pymupdf as pdf

MARKER = re.compile(r"\[\[icon:\d+\]\]")
PAD = 1.25  # each side, independent of justification / font shrinkage


def paths_with_bounds(page):
    paths = page.get_drawings()
    painted = page.get_bboxlog() if any("s" in p["type"] for p in paths) else ()
    return [(p, p["rect"] if p["type"] == "f" else p["rect"] | pdf.Rect(painted[p["seqno"]][1]))
            for p in paths]


def find_gaps(spans, paths, used):
    """Anchor a composite at its position among the source characters.

    Work from glyph boxes, not words: a comma counts as a neighbour, whereas a
    synthesized space may cover some or all of the actual drawing.
    """
    prev, blanks = None, []
    for s in spans:
        for i, c in enumerate(s["chars"]):
            if not c["c"].strip():
                blanks.append((s, i, (c["bbox"][0] + c["bbox"][2]) / 2))
                continue
            r = pdf.Rect(c["bbox"])
            em = s["size"]
            if prev is not None and 1 < r.x0 - prev.x1 <= 2.5 * em:
                # Glyph advance boxes and path control points can overlap by a fraction of a pt.
                gap = pdf.Rect(prev.x1 - .35, min(prev.y0, r.y0) - .35,
                               r.x0 + .35, max(prev.y1, r.y1) + .35)
                ids = [n for n, (_, b) in enumerate(paths) if n not in used and gap.contains(b)]
                if ids:
                    box = pdf.Rect(paths[ids[0]][1])
                    for n in ids[1:]:
                        box |= paths[n][1]
                    if 1 <= box.width <= 2 * em and .25 * em <= box.height <= 1.35 * em:
                        # Keep explicit spaces on the correct side, even across style spans.
                        target, at = next(((sp, j) for sp, j, x in blanks if x >= box.x1), (s, i))
                        target.setdefault("icon_gaps", {})[at] = {"bbox": list(box), "paths": ids}
                        if not s["text"][:i].strip():
                            s["icon_before"] = True
                        used.update(ids)
            prev = r
            blanks.clear()


def mark_line(line, start):
    """Number in unit reading order; split-line translations keep the same markers."""
    icons = {}
    for s in line["spans"]:
        # Insert from right to left to preserve character offsets, number left to right.
        gaps = sorted(s.get("icon_gaps", {}).items())
        for j, (i, icon) in reversed(list(enumerate(gaps, start + len(icons)))):
            token = f"[[icon:{j}]]"
            s["text"] = s["text"][:i] + token + s["text"][i:]
            icons[token] = icon
    if icons:
        line["raw"] = "".join(s["text"] for s in line["spans"])
        line["icons"] = icons
    return len(icons)


def capture(page, units):
    """Resolve paths on the intact page; reject stale metadata before editing anything."""
    icons = [icon for u in units for icon in u["icons"].values()]
    if not icons:
        return []
    paths = paths_with_bounds(page)
    boxes = []
    for icon in icons:
        box = pdf.Rect(icon["bbox"]) + (-.05, -.05, .05, .05)
        ids = [i for i, (_, b) in enumerate(paths) if box.contains(b)]
        if not ids or ids != icon["paths"]:
            raise ValueError(f"Arte inline não corresponde ao PDF original: {box}")
        icon["drawings"] = [paths[i][0] for i in ids]
        boxes.append(box)
    return boxes


def erase(page, boxes):
    if boxes:
        # Separate pass: NEVER use graphics removal with line / paragraph annotations.
        for box in boxes:
            page.add_redact_annot(box, fill=False)
        page.apply_redactions(images=pdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                              text=pdf.PDF_REDACT_TEXT_NONE)


def draw(page, icon, x, baseline):
    """Replay only the selected vectors (no background patch or rasterized clipping)."""
    offset = pdf.Point(x + PAD - icon["bbox"][0], baseline - icon["base"])
    shape = page.new_shape()
    for p in icon["drawings"]:
        for op, *args in p["items"]:
            if op == "l":
                shape.draw_line(*(pt + offset for pt in args))
            elif op == "c":
                shape.draw_bezier(*(pt + offset for pt in args))
            elif op == "qu":
                q = args[0]
                shape.draw_quad(pdf.Quad([pt + offset for pt in q]))
            elif op == "re":
                r, orientation = args
                if orientation == 1:
                    shape.draw_rect(pdf.Rect(r.tl + offset, r.br + offset))
                else:
                    shape.draw_polyline([pt + offset for pt in (r.bl, r.tl, r.tr, r.br, r.bl)])
            else:
                raise ValueError(f"Operação vetorial desconhecida: {op}")
        shape.finish(color=p["color"], fill=p["fill"], width=p["width"] or 0,
                     closePath=p["closePath"], even_odd=p["even_odd"], dashes=p["dashes"],
                     lineCap=max(p["lineCap"] or (0,)), lineJoin=p["lineJoin"] or 0,
                     stroke_opacity=p["stroke_opacity"] if p["color"] else 1,
                     fill_opacity=p["fill_opacity"] if p["fill"] else 1)
    shape.commit()
