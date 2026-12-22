"""Фото -> конспект. Используется окном программы и командной строкой."""
import base64
import re
import time
from html import escape
from pathlib import Path

import cv2

from . import condense, docx_out, layout, llm, ocr, textfix


class Cancelled(Exception):
    pass


def make(photos, out_dir, title="", lang="auto", model=None, progress=lambda pct, text: None, stop=lambda: False):
    """-> dict с путями, числом страниц и списком мест для проверки."""
    t0 = time.time()
    pages, doubts, langs = [], [], []
    part = 60 if model else 85
    for n, p in enumerate(photos, 1):
        if stop():
            raise Cancelled
        progress(int((n - 1) / len(photos) * part), f"Читаю фото {n} из {len(photos)}")
        els, ds, lg = ocr.read_photo(p, n, lang)
        pages.append(els)
        doubts += ds
        langs.append(lg)
    if not any(pages):
        raise RuntimeError("На фото не нашлось текста. Проверьте резкость и освещение.")
    lg = max(set(langs), key=langs.count)
    uni = textfix.unify([t for p in pages for e in p if e.kind != "command"
                         for t in [e.text, *(c[4] for c in e.cells)]])
    for e in (e for p in pages for e in p if e.kind != "command"):
        e.text, e.cells = uni(e.text), [(*c[:4], uni(c[4])) for c in e.cells]
    for d in doubts:
        d.token = uni(d.token)
    full = [[(e.kind, e.text, e.cells) for e in p] for p in pages]
    notes, dropped = [], []
    secs = condense.merge(pages, notes)
    doubts += [ocr.Doubt(p, t, why) for p, t, why in notes]
    title = title.strip()
    if not title and secs and secs[0].title:
        title = secs[0].title
    title = title or condense.L[lg]["title"]
    brain, warn, done = None, "", [0]
    try:
        if model:
            progress(part, "Запускаю модель")
            try:
                brain = llm.LLM(model, lg, stop)
            except InterruptedError:
                raise Cancelled
            except (RuntimeError, OSError) as e:
                warn = f"{e}. Текст сокращён по правилам, без модели."

        def step(t):
            if stop():
                raise Cancelled
            progress(part + int(done[0] / max(1, len(secs)) * (92 - part)), t)
            done[0] += 1

        try:
            fall = condense.build(secs, brain, step, dropped)
        except InterruptedError:
            raise Cancelled
        if fall:
            warn = f"Ответы модели, не прошедшие проверку: {fall}. Там текст сокращён по правилам."
    finally:
        if brain:
            brain.close()
    progress(93, "Верстаю страницы")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^\w .-]+", "", title).strip(" .")[:60] or "Конспект"
    base, k = name, 2
    while any((out / f"{base}{x}").exists() for x in (".pdf", ".docx")):
        base = f"{name} {k}"
        k += 1
    toks = [d.token for d in doubts]
    pdf, doc, rep = out / f"{base}.pdf", out / f"{base}.docx", out / f"{base} - проверить.html"
    mk = layout.Maker(title, secs, lg, toks)
    cols, fs, n = mk.save(pdf)
    docx_out.save(doc, title, secs, lg, toks, cols, fs)
    report(rep, title, doubts, dropped, full)
    progress(100, "Готово")
    return dict(pdf=str(pdf), docx=str(doc), report=str(rep), pages=n, cols=cols, size=fs, doubts=doubts,
                warn=warn, seconds=round(time.time() - t0, 1), sections=secs, lang=lg, model=bool(brain))


def png(im):
    return base64.b64encode(cv2.imencode(".png", im)[1].tobytes()).decode()


def report(path, title, doubts, dropped, full):
    h = ["<!doctype html><meta charset=utf-8><title>Проверить</title><style>body{font:15px Arial,sans-serif;max-width:900px;"
         "margin:20px auto;padding:0 14px}td,th{border:1px solid #bbb;padding:5px 8px;text-align:left}table{border-collapse:"
         "collapse}img{max-width:420px;max-height:90px}summary{font-weight:bold;margin:16px 0 8px;cursor:pointer}</style>",
         f"<h2>{escape(title)}: что проверить</h2>"]
    if doubts:
        h.append("<table><tr><th>Фото<th>В конспекте<th>Причина<th>Как на фото</tr>")
        for d in doubts:
            im = f'<img src="data:image/png;base64,{png(d.crop)}">' if d.crop is not None and d.crop.size else ""
            h.append(f"<tr><td>{d.photo}<td><b>{escape(d.token)}</b><td>{escape(d.reason)}<td>{im}</tr>")
        h.append("</table>")
    else:
        h.append("<p>Сомнительных мест программа не нашла. Важные числа всё равно сверьте с фото.</p>")
    if dropped:
        h.append("<details><summary>Что не вошло в конспект</summary><ul>" +
                 "".join(f"<li>{escape(x)}" for x in dropped) + "</ul></details>")
    h.append("<details><summary>Полный распознанный текст</summary>")
    for n, p in enumerate(full, 1):
        h.append(f"<h3>Фото {n}</h3>")
        for k, t, cells in p:
            if k == "table":
                g = condense.grid(ocr.El("table", cells=cells))
                h.append("<table>" + "".join("<tr>" + "".join(f"<td>{escape(c)}" for c in r) for r in g) + "</table>")
            else:
                h.append(f"<p>{'<b>' if k == 'heading' else ''}{escape(t)}</b></p>")
    h.append("</details>")
    Path(path).write_text("\n".join(h), encoding="utf-8")
