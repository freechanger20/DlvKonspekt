"""Объединение страниц, удаление повторов и сокращение. Числа, IP и команды не переписываются."""
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .ocr import El
from .textfix import LAT2CYR, digit_tokens, norm

L = {"ukr": dict(definition="Визначення", steps="Порядок дій", important="Важливо", commands="Команди", title="Конспект"),
     "rus": dict(definition="Определения", steps="Порядок действий", important="Важно", commands="Команды", title="Конспект")}

FILL = re.compile(
    r"\b(?:слід (?:зазначити|відмітити|відзначити|зауважити)|(?:необхідно|важливо|варто|потрібно) "
    r"(?:зазначити|відмітити|відзначити|зауважити|пам['’ʼ]ятати|розуміти)|як (?:відомо|вже зазначалося)|"
    r"таким чином|отже|крім того|окрім того|разом з тим|при цьому|у свою чергу|в свою чергу|"
    r"(?:следует|необходимо|важно|стоит|нужно) (?:отметить|заметить|помнить|понимать|учитывать)|как известно|"
    r"таким образом|итак|кроме того|вместе с тем|при этом|в свою очередь)\b(?:,?\s*(?:що|что))?,?\s*", re.I)
SHORT = [(r"\bу тому випадку,? якщо\b", "якщо"), (r"\bв том случае,? если\b", "если"),
         (r"\bдля того,? щоб\b", "щоб"), (r"\bдля того,? чтобы\b", "чтобы"),
         (r"\bу зв['’ʼ]язку з тим,? що\b", "бо"), (r"\bв связи с тем,? что\b", "так как"),
         (r",?\s*\bпризначен(?:ий|а|е|і) для\b", " для"), (r",?\s*\bпредназначен(?:ный|ная|ное|ные|а|о|ы)? для\b", " для"),
         (r"\s*—\s*(?:це|это)\s+", " — ")]
WARN = re.compile(r"заборон|не можна|небезпе|увага|обережно|запрещ|нельзя|опасн|внимание|осторожно|заземл", re.I)
KEY = re.compile(r"\d|\b(?:повин|має бути|мусить|необхідно|потрібно|лише|тільки|не|должен|должн|нужно|только|"
                 r"склада|входять|включа|состо|входят|називається|называется)", re.I)
DEF = re.compile(r"^([^.—–:]{2,70}?)\s+[—–-]\s+(?:(?:це|это)\s+)?(\S.*)$", re.S)
STOP = "який|яка|яке|які|якщо|коли|котор|если|когда"


@dataclass
class Block:
    kind: str                       # text | definition | list | steps | important | commands | table | sub
    items: list = field(default_factory=list)
    title: str = ""
    cells: list = field(default_factory=list)


@dataclass
class Section:
    title: str
    els: list = field(default_factory=list)
    blocks: list = field(default_factory=list)


def nums(s):
    return {t.replace("–", "-").lower() for t in digit_tokens(s)}


def same(a, b):
    return nums(a) == nums(b) and fuzz.ratio(norm(a), norm(b)) > 90


def merge(pages, notes):
    """Страницы -> разделы: склейка на стыках, повторы удаляются, расхождения попадают в notes."""
    flow = []
    for els in pages:
        if flow and els and flow[-1].kind in ("para", "item", "step") and els[0].kind == "para" \
                and not re.search(r"[.!?:;]$", flow[-1].text) and els[0].text[:1].islower():
            flow[-1].text += " " + els[0].text
            els = els[1:]
        flow += els
    secs, cur = [], None
    for e in flow:
        if e.kind == "heading" and e.level == 1:
            old = next((s for s in secs if same(s.title, e.text)), None)
            cur = old or Section(e.text)
            if not old:
                secs.append(cur)
        else:
            if cur is None:
                cur = Section("")
                secs.append(cur)
            cur.els.append(e)
    seen, tabs = [], []
    for s in secs:
        keep, prev_dup = [], False
        for e in s.els:
            if e.kind == "table":
                if _same_table(e, tabs, notes):
                    continue
                tabs.append(e)
            elif e.kind in ("para", "item") and len(e.text) > 25:
                if any(same(e.text, x) for x in seen):
                    continue
                seen.append(e.text)
            elif e.kind == "heading" and any(k.kind == "heading" and same(k.text, e.text) for k in keep):
                continue
            keep.append(e)
        # повтор последовательности шагов и команд целиком
        s.els = _drop_repeats(keep)
    return [s for s in secs if s.els or s.title]


def _drop_repeats(els):
    out, runs, i = [], [], 0
    while i < len(els):
        k = els[i].kind
        if k not in ("step", "command"):
            out.append(els[i])
            i += 1
            continue
        j = i
        while j < len(els) and els[j].kind == k:
            j += 1
        txt = "\n".join(e.text for e in els[i:j])
        if not any(same(txt, r) for r in runs):
            runs.append(txt)
            out += els[i:j]
        i = j
    return out


def grid(e):
    R, C = max(c[1] for c in e.cells), max(c[3] for c in e.cells)
    g = [[""] * C for _ in range(R)]
    for r0, _, c0, _, t in e.cells:
        g[r0][c0] = t
    return g


def _same_table(e, tabs, notes):
    g = grid(e)
    for t in tabs:
        h = grid(t)
        if len(h[0]) != len(g[0]) or fuzz.ratio(norm(" ".join(h[0])), norm(" ".join(g[0]))) < 88:
            continue
        rows = {norm(r[0]): r for r in h[1:] if r[0]}
        common = [r for r in g[1:] if norm(r[0]) in rows]
        if len(common) < 0.5 * max(1, len(g) - 1):
            continue
        for r in common:
            old = rows[norm(r[0])]
            for c, (a, b) in enumerate(zip(old, r)):
                if norm(a) == norm(b) or not b:
                    continue
                if nums(a) != nums(b) or fuzz.ratio(norm(a), norm(b)) < 80:
                    both = f"{a} / {b}" if a else b
                    i = h.index(old)
                    t.cells = [(*x[:4], both) if (x[0], x[2]) == (i, c) else x for x in t.cells]
                    notes.append((e.photo, both, f"расхождение: фото {t.photo} — «{a}», фото {e.photo} — «{b}»"))
        n = max(c[1] for c in t.cells)
        for i, r in enumerate(g[1:], 1):
            if norm(r[0]) not in rows:
                t.cells += [(n, n + 1, c[2], c[3], c[4]) for c in e.cells if c[0] == i]
                n += 1
        return True
    return False


def tidy(s):
    s = re.sub(r"\s+([,.;:!?])", r"\1", re.sub(r"\s+", " ", s)).strip()
    return s


def trim(s):
    """Убирает вводные обороты, ничего не меняя по смыслу."""
    t = FILL.sub("", s)
    for a, b in SHORT:
        t = re.sub(a, b, t, flags=re.I)
    t = tidy(t).lstrip(",; ")
    return t[:1].upper() + t[1:] if s[:1].isupper() else t


def sentences(t):
    p = re.split(r"(?<=[.!?])\s+(?=[А-ЯІЇЄҐЁA-Z«\"])", t)
    out = []
    for x in p:
        if out and re.search(r"\b(?:рис|табл|ім|див|напр|тис|хв|год|див|см|им|стр|ст|п)\.$", out[-1], re.I):
            out[-1] += " " + x
        else:
            out.append(x)
    return [x for x in out if x.strip()]


def rule_para(text, dropped):
    """Без модели: определения, предупреждения, перечни и фразы с фактами; остальное из длинных абзацев опускается."""
    out, plain = [], []
    ss = sentences(text)
    for i, s in enumerate(ss):
        t = trim(s)
        m = DEF.match(t)
        if WARN.search(t):
            out.append(Block("important", [t]))
        elif m and i == 0 and len(m[1].split()) <= 6 and not re.search(STOP, m[1], re.I) and not re.match(r"\d", m[2]):
            out.append(Block("definition", [m[1].strip() + " — " + m[2]]))
        elif len(ss) <= 2 or KEY.search(t):
            plain.append(t)
        else:
            dropped.append(s)
            continue
        if plain and (not out or out[-1].kind != "text"):
            out.append(Block("text", []))
        if plain:
            out[-1].items += plain
            plain = []
    for b in out:
        if b.kind == "text":
            b.items = [" ".join(b.items)]
    return out


def rule_run(els, dropped):
    out = []
    for e in els:
        if e.kind == "heading":
            out.append(Block("sub", title=e.text))
        elif e.kind == "step":
            _add(out, "steps", trim(e.text))
        elif e.kind == "item":
            _add(out, "list", re.sub(r"[;,.]$", "", trim(e.text)))
        else:
            for b in rule_para(e.text, dropped):
                if out and out[-1].kind == b.kind == "important":
                    out[-1].items += b.items
                else:
                    out.append(b)
    return out


def _add(out, kind, t):
    if out and out[-1].kind == kind:
        out[-1].items.append(t)
    else:
        out.append(Block(kind, [t]))


def build(secs, llm=None, step=lambda t: None, dropped=None):
    dropped = dropped if dropped is not None else []
    fall = 0
    for n, s in enumerate(secs, 1):
        step(f"Сокращаю раздел {n} из {len(secs)}: {s.title[:50]}")
        run = []

        def flush():
            nonlocal fall
            if not run:
                return
            for part in _parts(run):
                res = None
                if llm and sum(len(e.text) for e in part) > 160:
                    res = llm.condense(s.title, part)
                    fall += res is None
                s.blocks += res if res is not None else rule_run(part, dropped)
            run.clear()

        for e in s.els:
            if e.kind == "table":
                flush()
                s.blocks.append(Block("table", cells=e.cells))
            elif e.kind == "command":
                flush()
                _add(s.blocks, "commands", e.text)
            elif e.kind == "heading":           # подзаголовки модель не видит и не может переставить
                flush()
                s.blocks.append(Block("sub", title=e.text))
            else:
                run.append(e)
        flush()
    return fall


def _parts(els, limit=2600):
    out, size = [[]], 0
    for e in els:
        if out[-1] and size + len(e.text) > limit and e.kind != "step":
            out.append([])
            size = 0
        out[-1].append(e)
        size += len(e.text)
    return [p for p in out if p]


PREP = set("до на за від із зі не ні та що як це для при під над про по из от об ни или что как это под без".split())


def _places(text):
    """Каждое число в тексте с окружением: слова той же части фразы и соседние числа слева и справа."""
    toks, words, cut, last = [], [], False, None
    for raw in re.split(r"\s+", text):
        if n := nums(raw):
            toks.append(dict(n=n.pop(), left=set(words), right=set(), prev=last["n"] if last else "", next=""))
            if last:
                last["next"] = toks[-1]["n"]
            last = toks[-1]
            words, cut = [], False
        elif raw.lower() in ("і", "й", "та", "и", "а"):
            words, cut = [], True
        else:
            # однобуквенные единицы (В, А) важны, союзы и предлоги (і, з, в) нет
            ws = [w.lower()[:4] for w in re.findall(r"[^\W\d_]+|[%°]", raw)
                  if (len(w) > 1 or not w.islower()) and w.lower() not in PREP]
            words += ws
            if toks and not cut:
                toks[-1]["right"].update(ws)
        if raw.endswith((",", ";", ".", "!", "?")):
            words, cut = [], True
        if raw.endswith((".", "!", "?")):           # числа из разных предложений не соседи
            last = None
    return toks


def _shape(n):
    return "ip" if re.match(r"\d+(?:\.\d+){3}", n) else "name" if re.search(r"[^\W\d_]", n) else "num"


def swapped(els, blocks):
    """Числа, которые в ответе стоят на месте другого числа из исходника («порт 1» с адресом порта 2)."""
    src = [p for e in els for p in _places(e.text)]

    def score(o, s, near, pair):
        """Совпадение с той же стороны весит вдвое больше, чем с другой: порядок фраз модель менять может."""
        r = 0
        for a, b in (("left", "right"), ("right", "left")):
            r += len(o[a] & s[a]) + 0.5 * len(o[a] & s[b] - s[a])
        for a, b in (("prev", "next"), ("next", "prev")):
            if near and o[a] and o[a] not in pair:
                r += 2 if o[a] == s[a] else o[a] == s[b]
        return r

    bad = []
    for o in (p for b in blocks for i in b.items for p in _places(i)):
        own = [s for s in src if s["n"] == o["n"]]
        if not own:
            continue
        for s in src:
            if s["n"] == o["n"]:
                continue
            near = _shape(s["n"]) == _shape(o["n"])     # соседние числа сравнимы только у чисел одного вида
            pair = (o["n"], s["n"])                     # по самим этим числам не понять, кто из них где
            if score(o, s, near, pair) >= max((score(o, x, near, pair) for x in own), default=0) + 1:
                bad.append(o["n"])
                break
    # «порты 1 и 2 имеют адреса A и B соответственно»: пары задаёт только порядок, его менять нельзя
    rows = ["|".join(["", *(p["n"] for p in _places(i)), ""]) for b in blocks for i in b.items]
    for snt in (x for e in els for x in sentences(e.text) if re.search(r"відповідно|соответственно", x, re.I)):
        ns = [p["n"] for p in _places(snt)]
        if len(ns) > 3 and not any("|".join(["", *ns, ""]) in x for x in rows):
            bad += ns
    return bad


SPELLED = [r"од(?:ин|н\w{1,3})", r"дв(?:а|і|е|ох|ух|ом|ум)|вдвічі|вдвое", r"тр(?:и|ьох|[её]х|ьом|[её]м)|втроє|втрое",
           r"чотир\w+|четыр\w+", r"п['’ʼ]?ят(?:ь|и)", r"ш[іе]ст(?:ь|и)", r"с[іе]м(?:ь|и)?", r"в[іо]с[іе]?м(?:ь|и)?",
           r"дев['’ʼ]?ят(?:ь|и)", r"десят(?:ь|и)"]


def _known(text):
    """Числа, которые модель вправе написать: из текста, «два» цифрой 2, «от 0 до 25» как 0-25."""
    ps = _places(text)
    return nums(text) | {str(n) for n, x in enumerate(SPELLED, 1) if re.search(rf"\b(?:{x})\b", text, re.I)} | \
        {f"{a['n']}-{a['next']}" for a in ps if a["n"].isdigit() and a["next"].isdigit() and int(a["n"]) < int(a["next"])}


def _abbr(s):
    """Сокращения большими буквами; одинаковые на вид латинские и кириллические буквы не различаются."""
    return {"".join(LAT2CYR.get(ch, ch) for ch in w) for w in re.findall(r"[^\W\d_]{2,}", s) if w.isupper()}


def clean(els, blocks):
    """Убирает придуманные моделью запреты и обороты-пустышки, «определения» вида «Маса — 18 кг» делает текстом."""
    ban = any(WARN.search(e.text) for e in els)
    out, seen = [], []
    for b in blocks:
        for i in map(trim, b.items):
            if b.kind != "steps":
                if not i or (HARD.search(i) and not ban) or any(same(i, x) for x in seen):
                    continue
                seen.append(i)
            kind, m = b.kind, DEF.match(i)
            if kind == "definition" and not (m and len(m[1].split()) <= 6 and not re.match(r"(?:\S+\s+)?\d", m[2])):
                kind = "text"
            if kind == "important" and not ban:
                kind = "text"
            _add(out, kind, i)
    return out


def why(els, blocks, title=""):
    """Что не так с ответом модели, её же словами для повторной попытки. Пустая строка: ответ годится."""
    src = "\n".join(e.text for e in els)
    out = "\n".join([b.title + "\n" + "\n".join(b.items) for b in blocks])
    if not out.strip():
        return "порожня відповідь"
    if new := nums(out) - _known(src):
        return "цих чисел немає в тексті: " + ", ".join(sorted(new))
    if bad := swapped(els, blocks):
        return "ці числа стоять не на своєму місці: " + ", ".join(dict.fromkeys(bad))
    if new := _abbr(out) - _abbr(src + "\n" + title):
        return "цих скорочень немає в тексті, пиши слова повністю: " + ", ".join(sorted(new))
    if len(out) > 1.15 * len(src) + 60:
        return "відповідь довша за текст"
    words = lambda s: [w[:5] for w in re.findall(r"[^\W\d_]{5,}", s.lower())]
    known, got = set(words(src + "\n" + title)), words(out)
    if got and sum(w not in known for w in got) / len(got) > 0.3:
        return "багато слів, яких немає в тексті"
    steps = [e for e in els if e.kind == "step"]
    if steps and sum(len(b.items) for b in blocks if b.kind == "steps") != len(steps):
        return f"у блоці steps має бути кроків: {len(steps)}"
    return ""


def verify(els, blocks, title=""):
    """Проверка ответа модели. -> (годится, предложения исходника, которые надо вернуть)."""
    if why(els, blocks, title):
        return False, []
    no = nums("\n".join([b.title + "\n" + "\n".join(b.items) for b in blocks]))
    # диапазон 0-25 в ответе сохраняет и 0, и 25
    no |= {x for n in no if re.fullmatch(r"\d+-\d+", n) for x in n.split("-")}
    back, used = [], set()
    for e in els:
        for snt in (sentences(e.text) if e.kind == "para" else [e.text]):
            lost = nums(snt) - no
            warn = WARN.search(snt) and not _covered(snt, blocks, used)
            if lost or warn:
                back.append(trim(snt))
                no |= nums(snt)
    return True, back


HARD = re.compile(r"заборон|не можна|небезпе|запрещ|нельзя|опасн", re.I)


def arrange(blocks, back):
    """Предупреждения всегда в отдельном блоке, возвращённые фразы на своих местах: определения первыми."""
    out, warn = [], []
    for b in blocks:
        if b.kind == "steps":
            out.append(b)
            continue
        warn += [i for i in b.items if b.kind == "important" or HARD.search(i)]
        rest = [i for i in b.items if b.kind != "important" and not HARD.search(i)]
        if rest:
            out.append(Block(b.kind, rest))
    defs = []
    for t in back:
        if WARN.search(t):
            warn.append(t)
        elif DEF.match(t) and not re.search(STOP, DEF.match(t)[1], re.I):
            defs.append(t)
        else:
            out.append(Block("text", [t]))
    if defs:
        out.insert(0, Block("definition", defs))
    # одно предупреждение двумя фразами: короткая не нужна, если в ней нет ни одного своего слова
    ws = {t: {w[:5] for w in re.findall(r"[^\W\d_]{4,}", t.lower())} for t in warn}
    warn = [t for t in ws if not any(ws[t] < ws[x] and nums(t) <= nums(x) for x in ws)]
    if warn:
        out.append(Block("important", warn))
    return out


def _covered(snt, blocks, used):
    """Предупреждение сохранено, только если в одной фразе есть и запрет, и о чём он. Фраза засчитывается один раз."""
    stem = lambda t: {w[:5] for w in re.findall(r"[^\W\d_]{5,}", t.lower())}
    key, ws, neg = {m.lower()[:6] for m in WARN.findall(snt)}, stem(snt), re.compile(r"заборон|не |запрещ|нельзя", re.I)
    fit = [(len(ws & stem(i)), i) for b in blocks for i in b.items
           if i not in used and any(k in i.lower() for k in key) and bool(neg.search(snt)) <= bool(neg.search(i))]
    n, best = max(fit, default=(0, ""))
    if n and n >= 0.4 * len(ws):
        used.add(best)
        return True
    return False
