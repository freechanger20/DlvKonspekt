"""Тот же конспект в Word для ручных правок."""
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from .condense import L, grid
from .layout import GAP, MX, MY, A4, Marker, _fonts, term, widths


def _cols(sec, n):
    c = sec._sectPr.find(qn("w:cols"))
    if c is None:
        c = OxmlElement("w:cols")
        sec._sectPr.append(c)
    c.set(qn("w:num"), str(n))
    c.set(qn("w:space"), str(GAP * 20))


def save(path, title, secs, lang, doubts, cols, fs):
    _fonts()
    m, lb = Marker(doubts), L[lang]
    d = Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Arial", Pt(fs)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    st.element.rPr.rFonts.set(qn("w:cs"), "Arial")
    st.paragraph_format.space_after, st.paragraph_format.line_spacing = Pt(fs * 0.25), 1.0
    s = d.sections[0]
    s.page_width, s.page_height = Pt(A4[0]), Pt(A4[1])
    s.left_margin = s.right_margin = Pt(MX)
    s.top_margin = s.bottom_margin = Pt(MY)
    s.header_distance = s.footer_distance = Pt(12)
    full = A4[0] - 2 * MX
    cw = (full - GAP * (cols - 1)) / cols
    now = 1

    def mode(n):
        nonlocal now
        if n != now:
            _cols(d.add_section(WD_SECTION.CONTINUOUS), n)
            now = n

    def runs(p, t, bold=False, font=None, size=None):
        for x, bad in m.split(t):
            r = p.add_run(x)
            r.bold = bold
            if font:
                r.font.name = font
            if size:
                r.font.size = Pt(size)
            if bad:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        return p

    def head(t, lvl):
        p = d.add_heading(level=lvl)
        for x, bad in m.split(t):
            r = p.add_run(x)
            r.font.name, r.font.size, r.bold = "Arial", Pt(fs + (1.5 if lvl == 1 else 0)), True
            r._element.rPr.rFonts.set(qn("w:ascii"), "Arial")
            r._element.rPr.rFonts.set(qn("w:hAnsi"), "Arial")
            r.font.color.rgb = RGBColor(0, 0, 0)
            if bad:
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(fs * 0.5 if lvl == 1 else 2), Pt(2)
        p.paragraph_format.keep_with_next = True

    def shade(p, fill, bar):
        pr = p._p.get_or_add_pPr()
        b = OxmlElement("w:pBdr")
        e = OxmlElement("w:left")
        for k, v in (("val", "single"), ("sz", "18"), ("space", "4"), ("color", bar)):
            e.set(qn("w:" + k), v)
        b.append(e)
        h = OxmlElement("w:shd")
        for k, v in (("val", "clear"), ("color", "auto"), ("fill", fill)):
            h.set(qn("w:" + k), v)
        # порядок элементов в pPr важен для Word
        pr.insert_element_before(b, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")
        pr.insert_element_before(h, "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")
        p.paragraph_format.left_indent = Pt(6)
        p.paragraph_format.space_after = Pt(1)

    if title:
        p = runs(d.add_paragraph(), title, True, size=fs + 4)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    mode(cols)
    for sec in secs:
        tabs_wide = {id(b): cols > 1 and not widths(grid(b), fs - 0.5, cw)[1] for b in sec.blocks if b.kind == "table"}
        if sec.title and sec.title != title:
            if sec.blocks and tabs_wide.get(id(sec.blocks[0])):
                mode(1)
            else:
                mode(cols)
            head(sec.title, 1)
        for n, b in enumerate(sec.blocks):
            nxt = sec.blocks[n + 1] if b.kind == "sub" and n + 1 < len(sec.blocks) else b
            mode(1 if tabs_wide.get(id(nxt)) else cols)
            if b.kind == "sub" or (b.title and b.kind != "important"):
                head(b.title, 2)
            if b.kind == "table":
                g = grid(b)
                wd = widths(g, fs - 0.5, full if tabs_wide[id(b)] else cw)[0]
                t = d.add_table(len(g), len(g[0]), style="Table Grid")
                t.autofit = False
                for r0, r1, c0, c1, _ in b.cells:
                    if r1 - r0 > 1 or c1 - c0 > 1:
                        t.cell(r0, c0).merge(t.cell(r1 - 1, c1 - 1))
                for c, x in enumerate(wd):
                    t.columns[c].width = Pt(x)
                for r0, r1, c0, c1, txt in b.cells:
                    c = t.cell(r0, c0)
                    c.width = Pt(sum(wd[c0:c1]))
                    p = runs(c.paragraphs[0], txt, r0 == 0, size=fs - 0.5)
                    p.paragraph_format.space_after = Pt(0)
                    if r0 == 0:
                        h = OxmlElement("w:shd")
                        for k, v in (("val", "clear"), ("color", "auto"), ("fill", "E8E8E8")):
                            h.set(qn("w:" + k), v)
                        c._tc.get_or_add_tcPr().append(h)
                for r in t.rows:
                    pr = r._tr.get_or_add_trPr()
                    pr.append(OxmlElement("w:cantSplit"))
                p = d.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = Pt(5)
            for k, i in enumerate(b.items):
                p = d.add_paragraph()
                if b.kind == "definition":
                    a, rest = term(i)
                    if a:
                        runs(p, a, True)
                    runs(p, rest)
                elif b.kind in ("list", "steps"):
                    ind = fs * (1.0 if b.kind == "list" else 1.6)
                    p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Pt(ind), Pt(-ind)
                    p.paragraph_format.tab_stops.add_tab_stop(Pt(ind))
                    p.paragraph_format.space_after = Pt(1)
                    p.add_run("•\t" if b.kind == "list" else f"{k + 1}.\t")
                    runs(p, i)
                elif b.kind == "important":
                    if k == 0:
                        runs(p, lb["important"] + ": ", True)
                    runs(p, i)
                    shade(p, "FDF0EE", "C0392B")
                elif b.kind == "commands":
                    runs(p, i, font="Courier New", size=fs - 1)
                    shade(p, "F3F3F3", "555555")
                else:
                    runs(p, i)
    mode(1)          # завершающий разрыв: Word выравнивает колонки последнего раздела
    d.core_properties.title, d.core_properties.author = title or "Конспект", ""
    d.save(str(path))
