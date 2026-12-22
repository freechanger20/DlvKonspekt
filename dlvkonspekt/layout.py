"""Вёрстка PDF: сама выбирает 1 или 2 колонки и самый крупный шрифт, при котором страниц минимум."""
import re
from html import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from . import paths
from .condense import L, grid

W, H = A4
MX, MY, GAP = 26, 26, 14
SIZES = (11, 10.5, 10, 9.5, 9)
_ready = False


def _fonts():
    global _ready
    if _ready:
        return
    for n, f in (("S", "Sans-Regular"), ("SB", "Sans-Bold"), ("SI", "Sans-Italic"), ("SX", "Sans-BoldItalic"),
                 ("M", "Mono-Regular")):
        pdfmetrics.registerFont(TTFont(n, str(paths.fonts() / f"Liberation{f}.ttf")))
    pdfmetrics.registerFontFamily("S", normal="S", bold="SB", italic="SI", boldItalic="SX")
    _ready = True


class Marker:
    """Подсвечивает сомнительные места."""
    def __init__(self, tokens):
        toks = sorted({t for t in tokens if t}, key=len, reverse=True)
        self.re = re.compile(r"(?<![\w.])(" + "|".join(map(re.escape, toks)) + r")(?!\w)") if toks else None

    def split(self, s):
        """-> [(текст, сомнительно?)]"""
        if not self.re:
            return [(s, False)]
        p = self.re.split(s)
        return [(x, i % 2 == 1) for i, x in enumerate(p) if x]

    def html(self, s):
        return "".join(f'<font backColor="#ffe066">{escape(x)}</font>' if d else escape(x) for x, d in self.split(s))


def term(s):
    a, d, b = s.partition(" — ")
    return (a, d + b) if d and len(a) < 80 else ("", s)


def widths(g, fs, avail, bold="SB"):
    """Ширина столбцов по содержимому. -> (ширины, удобно ли в avail)."""
    sw = pdfmetrics.stringWidth
    pad = 8
    n = len(g[0])
    nat = [max(sw(r[c], bold, fs) for r in g) + pad for c in range(n)]
    low = [max(max((sw(x, bold, fs) for x in re.split(r"[\s]+", r[c])), default=0) for r in g) + pad for c in range(n)]
    if sum(nat) <= avail:
        k = avail / sum(nat)
        return [x * k for x in nat], True
    if sum(low) >= avail:
        k = avail / sum(low)
        return [x * k for x in low], False
    extra = [a - b for a, b in zip(nat, low)]
    k = (avail - sum(low)) / sum(extra)
    return [b + e * k for b, e in zip(low, extra)], sum(nat) < 2.2 * avail


class Maker:
    def __init__(self, title, secs, lang, doubts):
        _fonts()
        self.title, self.secs, self.lb, self.m = title, secs, L[lang], Marker(doubts)

    def styles(self, fs):
        b = ParagraphStyle("b", fontName="S", fontSize=fs, leading=fs * 1.18, spaceAfter=fs * 0.25)
        P = lambda n, **k: ParagraphStyle(n, parent=b, **k)
        self.b = b
        self.li = P("li", leftIndent=fs * 1.0, bulletIndent=1, spaceAfter=fs * 0.12)
        self.st = P("st", leftIndent=fs * 1.55, bulletIndent=1, spaceAfter=fs * 0.15)
        self.h1 = P("h1", fontName="SB", fontSize=fs + 1.5, leading=(fs + 1.5) * 1.15, spaceAfter=fs * 0.25)
        self.h2 = P("h2", fontName="SB", spaceAfter=fs * 0.15)
        self.tl = P("tl", fontName="SB", fontSize=fs + 4, leading=(fs + 4) * 1.15, alignment=1, spaceAfter=fs * 0.4)
        self.td = P("td", fontSize=fs - 0.5, leading=(fs - 0.5) * 1.12, spaceAfter=0)
        self.th = ParagraphStyle("th", parent=self.td, fontName="SB")
        self.co = P("co", fontName="M", fontSize=fs - 1, leading=(fs - 1) * 1.2, spaceAfter=0)

    def box(self, body, w, bar, bg):
        t = Table([[body]], colWidths=[w])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 2.2, bar),
                               ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                               ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    def table(self, b, w, fs):
        g = grid(b)
        cw, ok = widths(g, fs - 0.5, w)
        data = [[Paragraph(self.m.html(t), self.th if r == 0 else self.td) for t in row] for r, row in enumerate(g)]
        t = Table(data, colWidths=cw, repeatRows=1)
        st = [("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
              ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
              ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
        for r0, r1, c0, c1, _ in b.cells:
            if r1 - r0 > 1 or c1 - c0 > 1:
                st.append(("SPAN", (c0, r0), (c1 - 1, r1 - 1)))
        t.setStyle(TableStyle(st))
        return t, ok

    def flow(self, b, w, fs):
        m, out = self.m.html, []
        if b.title and b.kind != "important":
            out.append(Paragraph(m(b.title), self.h2))
        if b.kind in ("text", "definition"):
            for i in b.items:
                a, rest = term(i) if b.kind == "definition" else ("", i)
                out.append(Paragraph((f"<b>{m(a)}</b>" if a else "") + m(rest), self.b))
        elif b.kind == "list":
            out += [Paragraph(m(i), self.li, bulletText="•") for i in b.items]
        elif b.kind == "steps":
            out += [Paragraph(m(i), self.st, bulletText=f"{n}.") for n, i in enumerate(b.items, 1)]
        elif b.kind == "important":
            out.append(self.box([Paragraph(f"<b>{self.lb['important']}:</b> " + m(i) if n == 0 else m(i), self.td)
                                 for n, i in enumerate(b.items)], w, colors.HexColor("#c0392b"), colors.HexColor("#fdf0ee")))
            out.append(Spacer(1, fs * 0.35))
        elif b.kind == "commands":
            out.append(self.box([Paragraph(m(i), self.co) for i in b.items], w, colors.HexColor("#555555"),
                                colors.HexColor("#f3f3f3")))
            out.append(Spacer(1, fs * 0.35))
        return out

    def units(self, cols, fs):
        """Неделимые куски: [(широкий?, ширина, [flowables])]. Заголовок всегда вместе со следующим куском."""
        self.styles(fs)
        cw = (W - 2 * MX - GAP * (cols - 1)) / cols
        full = W - 2 * MX
        out, head = [], []

        def put(wide, w, fl):
            nonlocal head
            out.append((wide, w, head + fl))
            head = []

        for s in self.secs:
            if s.title and self.m.html(s.title) and s.title != self.title:
                if out:
                    head.append(Spacer(1, fs * 0.45))
                head.append(Paragraph(self.m.html(s.title), self.h1))
            for b in s.blocks:
                if b.kind == "sub":
                    head.append(Paragraph(self.m.html(b.title), self.h2))
                    continue
                if b.kind == "table":
                    t, ok = self.table(b, cw, fs)
                    wide = cols > 1 and not ok
                    if wide:
                        t, _ = self.table(b, full, fs)
                    put(wide, full if wide else cw, [t, Spacer(1, fs * 0.5)])
                    continue
                fl = self.flow(b, cw, fs)
                if b.kind in ("text", "definition", "list", "steps") and len(fl) > 1:
                    first = 2 if b.title else 1
                    put(False, cw, fl[:first])
                    for f in fl[first:]:
                        put(False, cw, [f])
                else:
                    put(False, cw, fl)
        if head:
            put(False, cw, [])
        return out, cw

    def draw(self, cols, fs, canvas=None):
        """-> (страниц, заполнение последней). canvas=None: только расчёт."""
        units, cw = self.units(cols, fs)
        dummy = canvas or Canvas("x.pdf", pagesize=A4)
        top, room = H - MY, H - 2 * MY - 8
        st = dict(page=1, y=top)

        def measure(u):
            hs, prev = [], 0
            for f in u[2]:
                h = f.wrapOn(dummy, u[1], 10000)[1]
                hs.append((f, h, f.getSpaceAfter()))
            return hs, sum(h + s for _, h, s in hs)

        def paint(hs, x, y):
            for f, h, s in hs:
                if canvas:
                    f.drawOn(canvas, x, y - h)
                y -= h + s
            return y

        def newpage():
            if canvas:
                self.foot(canvas, st["page"])
                canvas.showPage()
            st["page"] += 1
            st["y"] = top

        if self.title:
            p = Paragraph(self.m.html(self.title), self.tl)
            h = p.wrapOn(dummy, W - 2 * MX, 10000)[1]
            st["y"] = paint([(p, h, fs * 0.4)], MX, st["y"])

        def split_big(ms, limit):
            """Кусок выше страницы (длинная таблица) делится по строкам."""
            res = []
            for u, (hs, h) in ms:
                if h <= limit:
                    res.append((u, (hs, h)))
                    continue
                buf = []
                for f in u[2]:
                    used = sum(x.wrapOn(dummy, u[1], 10000)[1] + x.getSpaceAfter() for x in buf)
                    f.wrapOn(dummy, u[1], 10000)
                    pcs = f.splitOn(dummy, u[1], limit - used - 2)
                    if len(pcs) > 1:
                        nu = (u[0], u[1], buf + pcs[:1])
                        res.append((nu, measure(nu)))
                        nu = (u[0], u[1], pcs[1:])
                        res += split_big([(nu, measure(nu))], limit)
                        buf = []
                    else:
                        buf.append(f)
                if buf:
                    nu = (u[0], u[1], buf)
                    res.append((nu, measure(nu)))
            return res

        ms = split_big([(u, measure(u)) for u in units], room)
        i = 0
        while i < len(ms):
            u, (hs, h) = ms[i]
            left = st["y"] - (H - top) - 8
            if cols == 1 or u[0]:
                if h > left and st["y"] < top:
                    newpage()
                    continue
                st["y"] = paint(hs, MX, st["y"])
                i += 1
                continue
            j = i
            while j < len(ms) and not ms[j][0][0]:
                j += 1
            grp = [x[1] for x in ms[i:j]]

            def fill(cap):
                res, n = [], 0
                for _ in range(cols):
                    acc, col = 0, []
                    while n < len(grp) and acc + grp[n][1] <= cap + 0.01:
                        acc += grp[n][1]
                        col.append(grp[n][0])
                        n += 1
                    res.append((col, acc))
                return res, n

            res, n = fill(left)
            if n == 0:
                newpage()
                continue
            if n == len(grp):                    # всё помещается: выравниваем колонки
                lo, hi = max(g[1] for g in grp), left
                while hi - lo > 1:
                    mid = (lo + hi) / 2
                    if fill(mid)[1] == len(grp):
                        hi = mid
                    else:
                        lo = mid
                res, n = fill(hi)
            for c, (col, _) in enumerate(res):
                y, x = st["y"], MX + c * (cw + GAP)
                for hs in col:
                    y = paint(hs, x, y)
            low = st["y"] - max(a for _, a in res)
            if canvas and len(res) > 1 and res[1][0]:
                canvas.setStrokeColor(colors.HexColor("#bbbbbb"))
                canvas.setLineWidth(0.4)
                canvas.line(MX + cw + GAP / 2, st["y"], MX + cw + GAP / 2, low + 3)
            st["y"] = low
            i += n
            if n < len(grp):
                newpage()
        if canvas:
            self.foot(canvas, st["page"])
        return st["page"], (top - st["y"]) / (top - MY)

    def foot(self, c, n):
        c.setFont("S", 7.5)
        c.setFillGray(0.4)
        c.drawRightString(W - MX, 14, str(n))
        c.setFillGray(0)

    def best(self):
        res = {(c, s): self.draw(c, s) for c in (1, 2) for s in SIZES}
        pages = min(p for p, _ in res.values())
        ok = [(s, -f, c) for (c, s), (p, f) in res.items() if p == pages]
        s, _, c = max(ok)
        return c, s, pages

    def save(self, path):
        c, s, n = self.best()
        cv = Canvas(str(path), pagesize=A4)
        cv.setTitle(self.title or "Конспект")
        self.draw(c, s, cv)
        cv.save()
        return c, s, n
