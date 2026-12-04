#!/usr/bin/env python3
"""Build the audience deck as a native, editable Google Slides presentation from guide/story.json.

Every slide is real text boxes and shapes (no screenshots) and the presenter notes go into the speaker notes. It talks to Google through the `gws` CLI,
so `gws auth login -s slides,drive` must have been run once.
Usage: build_gslides.py [--title TEXT] [--pptx FILE | --dry-run [--out FILE]]
  --pptx      write a native .pptx (pip install python-pptx); Google Drive converts it to Google Slides when uploaded
  --dry-run   write the requests to a JSON file and call nothing (default file: local/out/gslides-requests.json)"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORY = json.loads((ROOT / "guide" / "story.json").read_text())
P = 720 / 1280          # the HTML design is 1280x720 px; Slides is 720x405 pt
INSET_X, INSET_Y = 7.2, 3.6   # default text box insets in pt, compensated in the geometry
FONT = "Inter"
C = {"blue": "0B64DD", "teal": "48EFCF", "yellow": "FEC514", "midnight": "153385", "dev": "101C3F", "ink": "1C1E23", "body": "343741", "grey": "F5F7FA", "line": "D3DAE6", "white": "FFFFFF", "pale": "DCE9FB"}
TONE = {"ok": "blue", "std": "teal", "warn": "yellow", "plain": "dev"}


def rgb(h):
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255, "blue": int(h[4:6], 16) / 255}


def est_lines(text, size, width, bold=False):
    cw = size * (0.57 if bold else 0.53)
    lines = 0
    for part in text.split("\n"):
        longest = max((len(w) for w in part.split()), default=0)
        if longest * size * (0.64 if bold else 0.58) > width:
            lines += 12                      # a single word wider than the box would break mid-word: treat as not fitting
        lines += max(1, math.ceil(len(part) * cw / width))
    return lines


def est_h(text, size, width, bold=False, lh=1.26):
    return est_lines(text, size, width, bold) * size * lh


class Deck:
    def __init__(self):
        self.reqs = []
        self.n = 0

    def oid(self, prefix):
        self.n += 1
        return f"{prefix}_{self.n:04d}"


class Slide:
    def __init__(self, deck, sid):
        self.d, self.id = deck, sid
        self.prims, self.bgc = [], None
        deck.reqs.append({"createSlide": {"objectId": sid, "slideLayoutReference": {"predefinedLayout": "BLANK"}}})

    def bg(self, color):
        self.bgc = color
        self.d.reqs.append({"updatePageProperties": {"objectId": self.id, "pageProperties": {"pageBackgroundFill": {"solidFill": {"color": {"rgbColor": rgb(C[color])}}}}, "fields": "pageBackgroundFill.solidFill.color"}})

    def _el(self, oid, x, y, w, h, shape):
        self.d.reqs.append({"createShape": {"objectId": oid, "shapeType": shape, "elementProperties": {"pageObjectId": self.id,
                            "size": {"width": {"magnitude": w, "unit": "PT"}, "height": {"magnitude": h, "unit": "PT"}},
                            "transform": {"scaleX": 1, "scaleY": 1, "translateX": x, "translateY": y, "unit": "PT"}}}})

    def rect(self, x, y, w, h, fill=None, line=None, alpha=1.0, round_=False, line_w=1.0):
        """Rectangle in design pixels (1280x720)."""
        self.prims.append(("rect", x, y, w, h, fill, line, alpha, round_, line_w))
        oid = self.d.oid("r")
        self._el(oid, x * P, y * P, w * P, h * P, "ELLIPSE" if round_ == "ellipse" else "ROUND_RECTANGLE" if round_ else "RECTANGLE")
        props, fields = {}, []
        if fill:
            props["shapeBackgroundFill"] = {"solidFill": {"color": {"rgbColor": rgb(C[fill])}, "alpha": alpha}}
            fields.append("shapeBackgroundFill.solidFill.color")
            fields.append("shapeBackgroundFill.solidFill.alpha")
        else:
            props["shapeBackgroundFill"] = {"propertyState": "NOT_RENDERED"}
            fields.append("shapeBackgroundFill.propertyState")
        if line:
            props["outline"] = {"outlineFill": {"solidFill": {"color": {"rgbColor": rgb(C[line])}}}, "weight": {"magnitude": line_w, "unit": "PT"}}
            fields += ["outline.outlineFill.solidFill.color", "outline.weight"]
        else:
            props["outline"] = {"propertyState": "NOT_RENDERED"}
            fields.append("outline.propertyState")
        self.d.reqs.append({"updateShapeProperties": {"objectId": oid, "shapeProperties": props, "fields": ",".join(fields)}})
        return oid

    def text(self, x, y, w, paras, k=1.0):
        """Text box at design pixels x, y, width w. paras: list of dicts (text, size, bold, italic, color, after). Returns the estimated height in design px."""
        paras = [p for p in paras if p.get("text")]
        if not paras:
            return 0
        full, spans, h = "", [], 0
        for i, p in enumerate(paras):
            size = p.get("size", 20) * k
            t = p["text"]
            start = len(full)
            full += t + ("\n" if i < len(paras) - 1 else "")
            spans.append((start, start + len(t), size, p))
            h += est_h(t, size, w, p.get("bold")) + p.get("after", 0) * k
        self.prims.append(("text", x, y, w, h, [(p, p.get("size", 20) * k) for p in paras]))
        oid = self.d.oid("t")
        self._el(oid, x * P - INSET_X, y * P - INSET_Y, w * P + 2 * INSET_X, h * P + 2 * INSET_Y + 4, "TEXT_BOX")
        self.d.reqs.append({"insertText": {"objectId": oid, "text": full}})
        for a, b, size, p in spans:
            style = {"fontFamily": FONT, "fontSize": {"magnitude": round(size * P, 1), "unit": "PT"}, "bold": bool(p.get("bold")), "italic": bool(p.get("italic")),
                     "foregroundColor": {"opaqueColor": {"rgbColor": rgb(C[p.get("color", "ink")])}}}
            self.d.reqs.append({"updateTextStyle": {"objectId": oid, "textRange": {"type": "FIXED_RANGE", "startIndex": a, "endIndex": b}, "style": style,
                                                   "fields": "fontFamily,fontSize,bold,italic,foregroundColor"}})
            self.d.reqs.append({"updateParagraphStyle": {"objectId": oid, "textRange": {"type": "FIXED_RANGE", "startIndex": a, "endIndex": max(b, a + 1)},
                                                        "style": {"spaceBelow": {"magnitude": round(p.get("after", 0) * k * P, 1), "unit": "PT"}, "lineSpacing": 100, "alignment": p.get("align", "START")}, "fields": "spaceBelow,lineSpacing,alignment"}})
        return h


def head(s, sl, dark=False, k=1.0, size=38):
    s.text(80, 42, 1000, [{"text": sl["chapter"].upper(), "size": 15, "bold": True, "color": "teal" if dark else "blue"}])
    s.rect(80, 70, 64, 3, fill="teal")
    size = size * k
    hh = s.text(80, 90, 1120, [{"text": sl["headline"], "size": size, "bold": True, "color": "white" if dark else "ink"}])
    y = 90 + hh + 14
    if sl.get("sub"):
        y += s.text(80, y, 1060, [{"text": sl["sub"], "size": 20 * k, "color": "white" if dark else "body"}]) + 10
    return y


def s_cover(s, sl, k):
    s.bg("blue")
    s.text(80, 60, 600, [{"text": "elastic", "size": 34, "bold": True, "color": "white"}])
    hh = s.text(80, 170, 1000, [{"text": sl["headline"], "size": 60 * k, "bold": True, "color": "white"}])
    sh = s.text(80, 170 + hh + 24, 900, [{"text": sl["sub"], "size": 24 * k, "color": "white"}])
    s.text(80, 640, 900, [{"text": sl["chapter"].upper(), "size": 15, "bold": True, "color": "teal"}])
    return max(170 + hh + 24 + sh + 40, 640)


def s_title(s, sl, k):
    s.bg("blue")
    y = head(s, sl, dark=True, k=k, size=36)
    if sl.get("sub_source"):
        y += s.text(80, y, 1060, [{"text": "Source: " + sl["sub_source"], "size": 14 * k, "italic": True, "color": "pale"}]) + 8
    y += 14
    n = len(sl["tiles"])
    w = (1120 - 20 * (n - 1)) / n
    hs = []
    for t in sl["tiles"]:
        hs.append(est_h(t["title"], 26 * k, w - 50, True) + est_h(t["text"], 18 * k, w - 50) + est_h(t["stake"], 17 * k, w - 50) + est_h(t.get("source", ""), 13 * k, w - 50) + 52)
    H = max(hs)
    for i, t in enumerate(sl["tiles"]):
        x = 80 + i * (w + 20)
        s.rect(x, y, w, H, fill="white", alpha=0.12, round_=True)
        s.rect(x, y, 6, H, fill="teal")
        s.text(x + 26, y + 18, w - 50, [{"text": t["title"], "size": 26, "bold": True, "color": "white", "after": 8}, {"text": t["text"], "size": 18, "color": "pale", "after": 12},
                                          {"text": t["stake"], "size": 17, "color": "white", "after": 8}, {"text": t.get("source", ""), "size": 13, "italic": True, "color": "pale"}], k)
    return y + H


def s_columns(s, sl, k):
    y = head(s, sl, k=k)
    n = len(sl["columns"])
    band = sl.get("advisor_band")
    if band:
        bh = est_h(band["title"], 24 * k, 1000, True) + est_h(band["text"], 18 * k, 1000) + 28
        s.rect(80, y, 1120, bh, fill="blue", round_=True)
        s.rect(80, y, 10, bh, fill="teal")
        s.text(120, y + 14, 1040, [{"text": band["title"], "size": 24, "bold": True, "color": "white", "after": 4}, {"text": band["text"], "size": 18, "color": "white"}], k)
        y += bh + 16
    else:
        y += 8
    w = (1120 - 18 * (n - 1)) / n
    iw = w - 44
    small = n > 3
    ts, bs = (21 if small else 24) * k, (17 if small else 19) * k
    cards = []
    for i, c in enumerate(sl["columns"], 1):
        paras = []
        if sl.get("numbered"):
            paras.append(("num", None))
        paras.append(({"text": c["title"], "size": ts, "bold": True, "after": 8}, None))
        if c.get("text"):
            paras.append(({"text": c["text"], "size": bs, "color": "body", "after": 8}, None))
        if c.get("ask_from"):
            q = next(st["advisor"]["prompt"] for st in STORY["demo"] if st["id"] == c["ask_from"])
            paras.append(({"text": "Ask the advisor: “" + q + "”", "size": bs - 1, "italic": True, "color": "body", "after": 8}, None))
        for it in c.get("items", []):
            paras.append(({"text": it, "size": bs, "color": "body", "after": 5}, None))
        if c.get("value"):
            paras.append(({"text": c["value"], "size": bs, "bold": True, "color": "dev", "after": 0}, None))
        cards.append(paras)
    hs = []
    for paras in cards:
        h = 46
        for p, _ in paras:
            h += 44 if p == "num" else est_h(p["text"], p["size"], iw, p.get("bold")) + p.get("after", 0)
        hs.append(h)
    H = max(hs)
    for i, (c, paras) in enumerate(zip(sl["columns"], cards)):
        x = 80 + i * (w + 18)
        s.rect(x, y, w, H, fill="white", line="line", round_=False)
        s.rect(x, y, w, 8, fill=TONE.get(c.get("tone"), "dev"))
        ty = y + 22
        if sl.get("numbered"):
            s.rect(x + 22, ty, 40, 40, fill="blue", round_="ellipse")
            s.text(x + 22, ty + 7, 40, [{"text": str(i + 1), "size": 20, "bold": True, "color": "white", "align": "CENTER"}], 1)
            ty += 48
        body = [p for p, _ in paras if p != "num"]
        s.text(x + 22, ty, iw, body, 1)
    y += H + 18
    if sl.get("bridge"):
        t = [{"text": sl["bridge"], "size": 23 * k, "bold": True, "color": "white", "after": 8 if sl.get("bridge_more") else 0}]
        if sl.get("bridge_more"):
            t.append({"text": sl["bridge_more"], "size": 19 * k, "color": "pale"})
        bh = sum(est_h(p["text"], p["size"], 1070, p.get("bold")) + p.get("after", 0) for p in t) + 32
        s.rect(80, y, 1120, bh, fill="dev", round_=True)
        s.text(105, y + 16, 1070, t, 1)
        y += bh + 14
    for key in ("foot", "foot2"):
        if sl.get(key):
            y += s.text(80, y, 1060, [{"text": sl[key], "size": 19 * k, "color": "body"}]) + 8
    return y


def s_question(s, sl, k):
    y = head(s, sl, k=k, size=36) + 16
    qh = est_h("“" + sl["quote"] + "”", 36 * k, 1000, True) + 56
    s.rect(80, y, 1120, qh, fill="dev", round_=True)
    s.rect(80, y, 10, qh, fill="teal")
    s.text(124, y + 28, 1040, [{"text": "“" + sl["quote"] + "”", "size": 36, "bold": True, "color": "white"}], k)
    y += qh + 26
    n = len(sl["labels"])
    w = (1120 - 18 * (n - 1)) / n
    H = max(est_h(x["title"], 24 * k, w - 44, True) + est_h(x["text"], 19 * k, w - 44) for x in sl["labels"]) + 46
    for i, lab in enumerate(sl["labels"]):
        x = 80 + i * (w + 18)
        s.rect(x, y, w, H, fill="white", line="dev", round_=True, line_w=1.5)
        s.text(x + 22, y + 20, w - 44, [{"text": lab["title"], "size": 24, "bold": True, "color": "blue", "after": 6}, {"text": lab["text"], "size": 19, "color": "body"}], k)
    y += H
    if sl.get("foot"):
        y += 20 + s.text(80, y + 20, 1060, [{"text": sl["foot"], "size": 21 * k, "color": "body"}])
    return y


def s_flow(s, sl, k):
    y = head(s, sl, k=k, size=34) + 8
    widths = [370, 222, 222, 222]
    gap = 28
    xs, x = [], 80
    for w in widths:
        xs.append(x)
        x += w + gap
    stages = []
    for i, st in enumerate(sl["stages"]):
        paras = [{"text": st["title"], "size": 19, "bold": True, "after": 8}]
        for g in st["groups"]:
            if g["title"]:
                paras.append({"text": g["title"].upper(), "size": 12, "bold": True, "color": "midnight", "after": 3})
            items = g["items"]
            for j, it in enumerate(items):
                paras.append({"text": ("• " if i == 0 else "") + it, "size": 15 if i == 0 else 16, "color": "body", "after": 6 if j < len(items) - 1 else 12})
        stages.append(paras)
    H = max(sum(est_h(p["text"], p["size"] * k, widths[i] - 32, p.get("bold")) + p.get("after", 0) * k for p in paras) for i, paras in enumerate(stages)) + 36
    colors = ["blue", "dev", "teal", "blue"]
    for i, paras in enumerate(stages):
        s.rect(xs[i], y, widths[i], H, fill="grey" if i == 2 else "white", line="line")
        s.rect(xs[i], y, widths[i], 8, fill=colors[i])
        s.text(xs[i] + 16, y + 22, widths[i] - 32, paras, k)
        if i < 3:
            s.text(xs[i] + widths[i] + 4, y + H / 2 - 18, 24, [{"text": "→", "size": 28, "bold": True, "color": "blue"}], 1)
    y += H + 18
    n = len(sl["foots"])
    w = (1120 - 16 * (n - 1)) / n
    fh = max(est_h(f, 18 * k, w - 44, True) for f in sl["foots"]) + 28
    for i, f in enumerate(sl["foots"]):
        x = 80 + i * (w + 16)
        s.rect(x, y, w, fh, fill="dev", round_=True)
        s.rect(x, y, 8, fh, fill="teal")
        s.text(x + 28, y + 14, w - 44, [{"text": f, "size": 18, "bold": True, "color": "white"}], k)
    return y + fh


BUILDERS = {"cover": s_cover, "title": s_title, "columns": s_columns, "flow": s_flow, "question": s_question}
BOTTOM = 650              # design px: nothing may reach below this


def build(title):
    deck = Deck()
    slides = []
    for sl in STORY["slides"]:
        for k in (1.4, 1.32, 1.25, 1.18, 1.12, 1.06, 1.0, 0.94, 0.88, 0.82, 0.76, 0.7):         # the largest scale that still fits
            mark = len(deck.reqs)
            s = Slide(deck, "s_" + sl["id"])
            bottom = BUILDERS[sl["kind"]](s, sl, k)
            if bottom <= BOTTOM or k == 0.7:
                if bottom > BOTTOM:
                    print(f"warning: slide {sl['id']} still ends at {bottom:.0f} px after shrinking", file=sys.stderr)
                slides.append((sl, s))
                break
            del deck.reqs[mark:]            # too tall: rebuild this slide a little smaller
    return deck, slides


def render_pptx(slides, path, title):
    """Write the same slides as a native .pptx (python-pptx). Google Drive converts it to an editable Google Slides deck on import."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Pt
    px = lambda v: Emu(int(v * 9525))                  # 1280x720 design px = 13.333x7.5 in
    prs = Presentation()
    prs.slide_width, prs.slide_height = px(1280), px(720)
    prs.core_properties.title = title
    blank = prs.slide_layouts[6]
    for sl, s in slides:
        sd = prs.slides.add_slide(blank)
        if s.bgc:
            sd.background.fill.solid()
            sd.background.fill.fore_color.rgb = RGBColor.from_string(C[s.bgc])
        for pr in s.prims:
            if pr[0] == "rect":
                _, x, y, w, h, fill, line, alpha, round_, line_w = pr
                shp = sd.shapes.add_shape(MSO_SHAPE.OVAL if round_ == "ellipse" else MSO_SHAPE.ROUNDED_RECTANGLE if round_ else MSO_SHAPE.RECTANGLE, px(x), px(y), px(w), px(h))
                if round_ is True:
                    shp.adjustments[0] = min(0.12, 14 / min(w, h))
                if fill:
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = RGBColor.from_string(C[fill])
                    if alpha < 1:
                        clr = shp.fill._xPr.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr")
                        a = clr.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}alpha", {"val": str(int(alpha * 100000))})
                        clr.append(a)
                else:
                    shp.fill.background()
                if line:
                    shp.line.color.rgb = RGBColor.from_string(C[line])
                    shp.line.width = Pt(line_w)
                else:
                    shp.line.fill.background()
                shp.shadow.inherit = False
            else:
                _, x, y, w, h, paras = pr
                tb = sd.shapes.add_textbox(px(x), px(y), px(w), px(h))
                tf = tb.text_frame
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
                tf.vertical_anchor = MSO_ANCHOR.TOP
                for i, (p, size) in enumerate(paras):
                    para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    para.space_after = Pt(p.get("after", 0) * (size / p.get("size", 20)) * 0.75)
                    if p.get("align") == "CENTER":
                        para.alignment = PP_ALIGN.CENTER
                    run = para.add_run()
                    run.text = p["text"]
                    f = run.font
                    f.name, f.size, f.bold, f.italic = FONT, Pt(round(size * 0.75, 1)), bool(p.get("bold")), bool(p.get("italic"))
                    f.color.rgb = RGBColor.from_string(C[p.get("color", "ink")])
        if sl.get("notes"):
            sd.notes_slide.notes_text_frame.text = "\n".join(sl["notes"])
    prs.save(path)


def gws(*args):
    r = subprocess.run(["gws", *args], capture_output=True, text=True)
    out = r.stdout[r.stdout.find("{"):] if "{" in r.stdout else r.stdout
    try:
        data = json.loads(out)
    except ValueError:
        sys.exit(f"gws failed: {r.stdout.strip()[:300]} {r.stderr.strip()[:300]}")
    if "error" in data:
        sys.exit(f"gws error: {data['error'].get('message')} (run: gws auth login -s slides,drive)")
    return data


def batch(pid, reqs):
    for i in range(0, len(reqs), 50):
        gws("slides", "presentations", "batchUpdate", "--params", json.dumps({"presentationId": pid}), "--json", json.dumps({"requests": reqs[i:i + 50]}))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--title", default="AI usage governance on Elastic")
    ap.add_argument("--pptx", metavar="FILE", help="write a native, editable .pptx (needs python-pptx) instead of calling Google; upload it to Drive to get Google Slides")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "local" / "out" / "gslides-requests.json"))
    a = ap.parse_args()
    deck, slides = build(a.title)
    if a.pptx:
        render_pptx(slides, a.pptx, a.title)
        print(f"{len(slides)} slides written to {a.pptx}")
        return
    if a.dry_run:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(deck.reqs, indent=1))
        print(f"{len(slides)} slides, {len(deck.reqs)} requests written to {a.out}; nothing sent")
        return
    pres = gws("slides", "presentations", "create", "--json", json.dumps({"title": a.title}))
    pid = pres["presentationId"]
    first = pres["slides"][0]["objectId"]
    batch(pid, deck.reqs + [{"deleteObject": {"objectId": first}}])
    full = gws("slides", "presentations", "get", "--params", json.dumps({"presentationId": pid}))
    notes = []
    for (sl, _), page in zip(slides, full["slides"]):
        nid = page["slideProperties"]["notesPage"]["notesProperties"]["speakerNotesObjectId"]
        text = "\n".join(sl.get("notes", []))
        if text:
            notes.append({"insertText": {"objectId": nid, "text": text}})
    batch(pid, notes)
    print(f"https://docs.google.com/presentation/d/{pid}/edit")


if __name__ == "__main__":
    main()
