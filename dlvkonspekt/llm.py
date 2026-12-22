"""Локальная модель через llama-server (только 127.0.0.1). Скачивается один раз."""
import json
import os
import socket
import subprocess
import time
import urllib.request

from . import paths
from .condense import Block, arrange, clean, verify, why

HF = "https://huggingface.co/Qwen/Qwen3-VL-{0}-Instruct-GGUF/resolve/main/Qwen3VL-{0}-Instruct-Q4_K_M.gguf"
MODELS = {"4B": HF.format("4B"), "8B": HF.format("8B")}
LANG = {"ukr": "українською мовою", "rus": "на русском языке"}

SYSTEM = """Ти робиш із навчального тексту дуже короткий конспект, як студент у зошиті. Пиши {lang}, мовою вихідного тексту.
Як скорочувати:
- пиши уривками фраз, а не реченнями: "Маса — 18 кг", "порт 67 — сервер, 68 — клієнт";
- загальний обсяг: приблизно половина вихідного тексту;
- викидай вступи, пояснення очевидного, загальні міркування, "використовується", "здійснюється", "є", "дозволяє";
- кожен рядок має бути зрозумілим сам по собі: "склад: прилад, чохол, ремінь", а не просто "прилад, чохол, ремінь";
- пов'язані факти об'єднуй в один рядок через кому або крапку з комою, один факт не повторюй двічі.
Чого не можна:
- додавати щось від себе; змінювати числа, IP-адреси, порти, назви обладнання; губити факти з числами та слова "не більше", "не менше", "до", "близько";
- придумувати скорочення слів, абревіатури та заборони, яких немає в тексті;
- скорочувати заборони та попередження про небезпеку: вони повністю, тип important.
Типи блоків:
- definition: лише що таке предмет, "Термін — пояснення" до 12 слів; характеристики й числа сюди не пиши;
- steps: лише нумерований порядок дій із тексту, один елемент на кожен крок, кількість і порядок не змінюй, без номерів;
- list: переліки та характеристики; text: решта.
Явні помилки розпізнавання у звичайних словах виправляй.

Приклад вихідного тексту:
{src}
Приклад відповіді:
{dst}"""

# пример на языке текста: по нему модель понимает нужную краткость лучше, чем по правилам
SAMPLE = {
    "ukr": ("Ліхтар — це переносний прилад, який призначений для освітлення місцевості в темний час доби. Варто зазначити, "
            "що правильний догляд дозволяє суттєво продовжити строк його служби. Ліхтар працює від батареї, повного заряду "
            "якої вистачає на 7 годин, а дальність освітлення становить 90 м. Після використання прилад необхідно "
            "протерти сухою тканиною. Заборонено розбирати ліхтар під час заряджання.",
            [("definition", ["Ліхтар — переносний прилад для освітлення в темряві"]),
             ("list", ["заряд — на 7 годин, дальність — 90 м", "після використання протерти сухою тканиною"]),
             ("important", ["Заборонено розбирати ліхтар під час заряджання"])]),
    "rus": ("Фонарь — это переносной прибор, который предназначен для освещения местности в тёмное время суток. Стоит отметить, "
            "что правильный уход позволяет существенно продлить срок его службы. Фонарь работает от батареи, полного заряда "
            "которой хватает на 7 часов, а дальность освещения составляет 90 м. После использования прибор необходимо "
            "протереть сухой тканью. Запрещается разбирать фонарь во время зарядки.",
            [("definition", ["Фонарь — переносной прибор для освещения в темноте"]),
             ("list", ["заряд — на 7 часов, дальность — 90 м", "после использования протереть сухой тканью"]),
             ("important", ["Запрещается разбирать фонарь во время зарядки"])])}


def system(lang):
    src, dst = SAMPLE[lang]
    dst = json.dumps({"blocks": [{"type": k, "items": i} for k, i in dst]}, ensure_ascii=False)
    return SYSTEM.format(lang=LANG[lang], src=src, dst=dst)


SCHEMA = {"type": "object", "required": ["blocks"], "properties": {"blocks": {
    "type": "array", "minItems": 1, "maxItems": 14, "items": {
        "type": "object", "required": ["type", "items"], "properties": {
            "type": {"enum": ["text", "definition", "list", "steps", "important"]},
            "items": {"type": "array", "minItems": 1, "maxItems": 30, "items": {"type": "string"}}}}}}}


def model_path(size):
    return paths.models_dir() / MODELS[size].rsplit("/", 1)[1]


def ready(size):
    return model_path(size).exists() and paths.llama_server() is not None


def download(size, progress=lambda done, total: None, stop=lambda: False):
    dst = model_path(size)
    part = dst.with_suffix(".part")
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(MODELS[size], headers={"User-Agent": "DlvKonspekt"})
    if have:
        req.add_header("Range", f"bytes={have}-")
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code != 416:
            raise
        part.unlink()
        return download(size, progress, stop)
    with r:
        if have and r.status != 206:
            have = 0
        total = have + int(r.headers.get("Content-Length") or 0)
        with open(part, "ab" if have else "wb") as f:
            while chunk := r.read(1 << 20):
                if stop():
                    return False
                f.write(chunk)
                have += len(chunk)
                progress(have, total)
    if total and have != total:
        raise OSError("Загрузка прервалась, нажмите ещё раз: продолжится с того же места")
    with open(part, "rb") as f:
        if f.read(4) != b"GGUF":
            part.unlink()
            raise OSError("Скачан не тот файл")
    os.replace(part, dst)
    return True


class LLM:
    def __init__(self, size="4B", lang="ukr", stop=lambda: False):
        self.lang, self.stop = lang, stop
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = open(paths.data_dir() / "llama.log", "wb")
        threads = max(2, min(8, (os.cpu_count() or 4) // 2 + 1))
        self.p = subprocess.Popen(
            [paths.llama_server(), "-m", str(model_path(size)), "-c", "8192", "-np", "1", "-t", str(threads),
             "--host", "127.0.0.1", "--port", str(self.port)],
            stdout=self.log, stderr=subprocess.STDOUT, creationflags=paths.NO_WINDOW)
        try:
            self._wait()
        except BaseException:
            self.close()
            raise

    def _open(self, req, timeout):
        # без системного прокси: запрос не должен выйти за пределы ноутбука
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout)

    def _wait(self):
        end = time.time() + 300
        while time.time() < end:
            if self.stop():
                raise InterruptedError
            if self.p.poll() is not None:
                raise RuntimeError("Модель не запустилась, подробности в llama.log")
            try:
                with self._open(f"http://127.0.0.1:{self.port}/health", 2) as r:
                    if r.status == 200:
                        return
            except OSError:
                pass
            time.sleep(0.5)
        raise RuntimeError("Модель слишком долго загружается")

    def ask(self, msgs):
        body = json.dumps({"messages": msgs, "temperature": 0.1, "max_tokens": 2200, "response_format": {
            "type": "json_schema", "json_schema": {"name": "k", "schema": SCHEMA}}}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions", body,
                                     {"Content-Type": "application/json"})
        with self._open(req, 1800) as r:
            return json.load(r)["choices"][0]["message"]["content"]

    def condense(self, title, els):
        """-> блоки или None, если ответ не прошёл проверку (тогда работают правила)."""
        mark = {"item": "- "}
        n, src = 0, []
        for e in els:
            n = n + 1 if e.kind == "step" else 0
            src.append((f"{n}. " if n else mark.get(e.kind, "")) + e.text)
        msgs = [{"role": "system", "content": system(self.lang)},
                {"role": "user", "content": f"Розділ: {title}\n\n" + "\n".join(src)}]
        for _ in range(2):
            if self.stop():
                raise InterruptedError
            try:
                txt = self.ask(msgs)
                blocks = [Block(b["type"], [i.strip() for i in b["items"] if i.strip()])
                          for b in json.loads(txt)["blocks"]]
            except (ValueError, KeyError, OSError):
                return None
            blocks = clean(els, blocks)
            ok, back = verify(els, blocks, title)
            if ok:
                return arrange(blocks, back)
            msgs += [{"role": "assistant", "content": txt}, {"role": "user", "content":
                     f"Помилка: {why(els, blocks, title)}. Напиши відповідь ще раз, виправ це, решту залиш такою ж короткою."}]
        return None

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(10)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.log.close()
