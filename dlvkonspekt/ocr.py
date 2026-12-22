"""Распознавание печатной страницы -> список элементов с координатами и списком сомнительных мест."""
import re
import subprocess
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import imaging, paths, textfix


@dataclass
class El:
    kind: str                 # heading | para | item | step | command | table
    text: str = ""
    photo: int = 0
    level: int = 1
    cells: list = field(default_factory=list)   # [(r0, r1, c0, c1, text)]
    y: float = 0


@dataclass
class Doubt:
    photo: int
    token: str
    reason: str
    crop: object = None


def _run(args):
    r = subprocess.run([paths.tesseract(), *map(str, args)], capture_output=True,
                       creationflags=paths.NO_WINDOW)
    if r.returncode:
        raise RuntimeError("Tesseract: " + r.stderr.decode("utf-8", "replace")[-400:])
    return r.stdout.decode("utf-8", "replace")


def tsv(images, lang, psm, extra=()):
    """Одним запуском распознаёт пачку изображений. -> по списку слов на каждое."""
    if not images:
        return []
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        names = []
        for i, im in enumerate(images):
            cv2.imencode(".png", im, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(str(d / f"{i}.png"))
            names.append(str(d / f"{i}.png"))
        (d / "l.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
        src = d / "l.txt" if len(names) > 1 else names[0]
        out = _run([src, "-", "--tessdata-dir", paths.tessdata(), "-l", lang, "--psm", psm, "--dpi", 300,
                    *extra, "-c", "tessedit_create_tsv=1"])
    res = [[] for _ in images]
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) < 12 or f[0] != "5" or not f[11].strip():
            continue
        page, b, p, l, _, x, y, w, h = map(int, f[1:10])
        res[page - 1].append(dict(key=(b, p, l), x=x, y=y, w=w, h=h, conf=float(f[10]), t=f[11].strip()))
    return res


def orientation(gray):
    k = 1600 / max(gray.shape)
    try:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "o.png"
            cv2.imencode(".png", cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))[1].tofile(str(f))
            o = _run([f, "-", "--tessdata-dir", paths.tessdata(), "--psm", 0, "-l", "osd"])
        rot = int(re.search(r"Rotate: (\d+)", o).group(1))
        conf = float(re.search(r"Orientation confidence: ([\d.]+)", o).group(1))
        return rot if conf > 2 else 0
    except (RuntimeError, AttributeError):
        return 0


def guess_lang(text):
    u = len(re.findall("[іїєґІЇЄҐ]", text))
    r = len(re.findall("[ыэъёЫЭЪЁ]", text))
    return "rus" if r > u else "ukr"


class Page:
    def __init__(self, gray, photo, lang):
        self.g, self.photo, self.lang = gray, photo, lang + "+eng"
        self.doubts, self.els = [], []

    def run(self):
        g = self.g
        tables = imaging.find_tables(g)
        rest = g.copy()
        for x0, y0, x1, y1, _ in tables:
            cv2.rectangle(rest, (x0 - 4, y0 - 4), (x1 + 4, y1 + 4), 255, -1)
        words = tsv([rest], self.lang, 3)[0]
        words = [w for w in words if w["conf"] > 15 and w["h"] < 200]
        crops, refs = [], []
        for ti, t in enumerate(tables):
            for ci, (_, _, _, _, b) in enumerate(t[4]):
                c = g[b[1] + 4:b[3] - 4, b[0] + 4:b[2] - 4]
                if c.size and (c < 128).mean() > 0.002:
                    crops.append(cv2.copyMakeBorder(c, 24, 24, 24, 24, cv2.BORDER_CONSTANT, value=255))
                    refs.append((ti, ci, b[0] + 4 - 24, b[1] + 4 - 24))
        inked = {r[:2] for r in refs}
        cellw = defaultdict(list)
        for (ti, ci, ox, oy), ws in zip(refs, tsv(crops, self.lang, 6)):
            for w in ws:
                w["x"] += ox
                w["y"] += oy
                cellw[ti, ci].append(w)
        self.check([w for w in words] + [w for v in cellw.values() for w in v])
        self.text(words)
        for ti, t in enumerate(tables):
            cells = []
            for ci, (r0, r1, c0, c1, _) in enumerate(t[4]):
                txt = ""
                lines = _lines(cellw[ti, ci])
                for ln in lines:
                    txt = _join(txt, " ".join(w["t"] for w in ln))
                if not lines and (ti, ci) in inked:
                    txt = self.blank(t[4][ci][4])
                txt = re.sub(r"^[|_\[\]\s]+|[|_\[\]\s]+$", "", txt)
                cells.append((r0, r1, c0, c1, txt))
            if any(c[4] for c in cells):
                self.els.append(El("table", photo=self.photo, cells=cells, y=t[1]))
        self.place()
        return self

    def check(self, words):
        """Исправляет слова, числа читает второй раз отдельно, расхождения отмечает."""
        nums = []
        for w in words:
            w["raw"] = w["t"]
            w["t"] = textfix.fix_ip(textfix.fix_word(w["t"]))
            if re.fullmatch(r"[\W_]*[\d./:]+[\W_]*", w["t"]) and re.search(r"\d", w["t"]) \
                    and (len(re.findall(r"\d", w["t"])) > 1 or w["conf"] < 90):
                nums.append(w)
        crops = []
        for w in nums:
            p = 10
            c = self.g[max(0, w["y"] - p):w["y"] + w["h"] + p, max(0, w["x"] - p):w["x"] + w["w"] + p]
            k = 48 / max(w["h"], 1)
            c = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
            crops.append(cv2.copyMakeBorder(c, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255))
        again = tsv(crops, "eng", 7, ("-c", "tessedit_char_whitelist=0123456789./:"))
        for w, a in zip(nums, again):
            one = re.sub(r"[^\d./:]", "", w["t"]).strip("./:")
            two = "".join(x["t"] for x in a).strip("./:")
            ip = textfix.IP.search(w["t"])
            if ip and not textfix.ip_ok(ip.group(1), ip.group(2) or ""):
                two_ip = textfix.IP.fullmatch(two)
                if two_ip and textfix.ip_ok(two_ip.group(1), two_ip.group(2) or ""):
                    w["t"] = w["t"].replace(one, two)
                    self.doubt(w, f"IP прочитан как {one}, исправлен на {two}")
                else:
                    self.doubt(w, "такого IP не бывает")
            elif two and one != two:
                self.doubt(w, f"второе чтение: {two}")
            elif w["conf"] < 60:
                self.doubt(w, "нечётко на фото")
            w["num"] = True
        # «VoIP-шлюз»: вторую половину смешанного слова читаем только кириллицей
        mix = [w for w in words if re.match(r"[A-Za-z]+-\S*[A-Za-z]", w["t"]) and w["conf"] < 70]
        crops = [cv2.copyMakeBorder(self.g[w["y"] - 6:w["y"] + w["h"] + 6, max(0, w["x"] - 6):w["x"] + w["w"] + 6],
                                    20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255) for w in mix if w["y"] > 6]
        for w, a in zip([w for w in mix if w["y"] > 6], tsv(crops, self.lang.split("+")[0], 7)):
            m = re.fullmatch(r"[^-]+-([а-яіїєґё]{3,})([.,;:]?)\W*", "".join(x["t"] for x in a), re.I)
            if m:
                w["t"] = w["t"].split("-")[0] + "-" + m[1].lower() + m[2]
                w["conf"] = max(w["conf"], min(x["conf"] for x in a))
        for w in words:
            if w.get("num"):
                continue
            if w["conf"] < (70 if re.search(r"\d", w["t"]) else 45) and len(w["t"]) > 2 and re.search(r"\w", w["t"]):
                self.doubt(w, "нечётко на фото")

    def blank(self, b):
        """В ячейке что-то есть, но текст не прочитан: прочерк или метка для проверки."""
        c = self.g[b[1] + 8:b[3] - 8, b[0] + 8:b[2] - 8]
        ys, xs = np.where(c < 128)
        if not len(ys) or len(ys) < 60:
            return ""
        if np.ptp(ys) < 0.35 * np.ptp(xs) and np.ptp(ys) < 16:
            return "—"
        self.doubts.append(Doubt(self.photo, "[?]", "ячейка не прочитана", self.g[b[1]:b[3], b[0]:b[2]]))
        return "[?]"

    def doubt(self, w, why):
        p, q = 14, 160
        y0, x0 = max(0, w["y"] - p), max(0, w["x"] - q)
        crop = self.g[y0:w["y"] + w["h"] + p, x0:w["x"] + w["w"] + q]
        tok = w["t"].strip(".,;:()«»\"'—-|")
        if tok:
            self.doubts.append(Doubt(self.photo, tok, why, crop))

    def stroke(self, w):
        c = self.g[w["y"]:w["y"] + w["h"], w["x"]:w["x"] + w["w"]]
        ink = (c < 140).astype(np.uint8)
        n = int(ink.sum())
        if n < 40:
            return 0
        per = sum(cv2.arcLength(k, True) for k in cv2.findContours(ink, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0])
        return 2 * n / max(per, 1)

    def text(self, words):
        lines = _lines(words)
        if not lines:
            return
        info = []
        for ln in lines:
            t = " ".join(w["t"] for w in ln).strip()
            sig = [w for w in ln if len(w["t"]) > 2] or ln
            info.append(dict(t=t, key=ln[0]["key"][:2], x=min(w["x"] for w in ln), y=min(w["y"] for w in ln),
                             y1=max(w["y"] + w["h"] for w in ln), x1=max(w["x"] + w["w"] for w in ln),
                             h=float(np.median([w["h"] for w in sig])),
                             s=float(np.median([self.stroke(w) for w in sig]))))
        info = [i for i in info if len(re.findall(r"\w", i["t"])) >= 2]
        if not info:
            return
        long = [i for i in info if len(i["t"]) > 40] or info
        mh, ms = np.median([i["h"] for i in long]), np.median([i["s"] for i in long])
        right = np.percentile([i["x1"] for i in info], 90)
        cur, prev = None, None

        def flush():
            nonlocal cur
            if cur:
                self.els.append(cur)
            cur = None

        for i in info:
            t = i["t"]
            bold, big = i["s"] > 1.22 * ms, i["h"] > 1.22 * mh
            if re.fullmatch(r"(стор\.?|с\.|-|—)?\s*\d{1,3}\s*[-—]?", t, re.I) and i["y"] > 0.92 * self.g.shape[0]:
                continue
            if textfix.is_cmd(t):
                flush()
                self.els.append(El("command", t, self.photo, y=i["y"]))
                prev = i
                continue
            step = re.match(r"^(\d{1,2})[.)]\s+(?=\S)", t)
            bul = re.match(r"^(?:[•●▪■◦*·+¢®©°»]|[-–—]|[eoе](?=\s))\s+(?=\S)", t)
            num = re.match(r"^\d{1,2}(?:\.\d{1,2})*\.?\s+[А-ЯІЇЄҐA-Z]", t)
            short = len(t) < 90 and not re.search(r"[.;,]$", t)
            if short and (bold or big) and re.search(r"[^\W\d]{2}", t) and (not bul):
                if cur is not None and cur.kind == "heading" and prev and i["y"] - prev["y1"] < 0.9 * mh \
                        and not num and prev["x1"] > 0.75 * right:
                    cur.text = _join(cur.text, t)
                else:
                    flush()
                    sub = re.match(r"^\d{1,2}\.\d", t) or t.endswith(":")
                    cur = El("heading", re.sub(r"\s*:$", "", t), self.photo, 2 if sub else 1, y=i["y"])
                prev = i
                continue
            if step or bul:
                flush()
                m = step or bul
                cur = El("step" if step else "item", t[m.end():], self.photo, y=i["y"])
                prev = i
                continue
            gap = prev is not None and i["y"] - prev["y1"] > 0.75 * mh
            indent = prev is not None and i["x"] - prev["x"] > 1.0 * mh and prev["x1"] < 0.9 * right
            new = cur is None or cur.kind == "heading" or gap or indent or \
                (i["key"] != prev["key"] and re.search(r"[.:;!?]$", cur.text) and cur.kind == "para")
            if new:
                flush()
                cur = El("para", t, self.photo, y=i["y"])
            else:
                cur.text = _join(cur.text, t)
            prev = i
        flush()

    def place(self):
        """Вставляет таблицы в поток текста по вертикали."""
        tabs = [e for e in self.els if e.kind == "table"]
        flow = [e for e in self.els if e.kind != "table"]
        for t in tabs:
            i = next((n for n, e in enumerate(flow) if e.y > t.y), len(flow))
            flow.insert(i, t)
        self.els = flow


def _lines(words):
    d, order = defaultdict(list), []
    for w in words:
        if w["key"] not in d:
            order.append(w["key"])
        d[w["key"]].append(w)
    return [sorted(d[k], key=lambda w: w["x"]) for k in order]


def _join(a, b):
    if not a:
        return b
    m = re.search(r"([^\W\d_])[-‐¬]$", a)
    if m and b[:1].islower():
        keep = re.search(r"[A-Z]{2,}[-‐]$", a)
        return (a if keep else a[:-1]) + b
    return a + " " + b


def read_photo(path, n, lang="auto"):
    gray = imaging.prepare(path, orientation)
    if lang == "auto":
        k = 0.6
        probe = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        lang = guess_lang(" ".join(w["t"] for w in tsv([probe], "ukr+rus", 3)[0]))
    p = Page(gray, n, lang).run()
    return p.els, p.doubts, lang
