"""Локальная модель через llama-server (только 127.0.0.1). Скачивается один раз."""
import json
import os
import socket
import subprocess
import time
import urllib.request

from . import paths
from .condense import Block, verify

HF = "https://huggingface.co/Qwen/Qwen3-VL-{0}-Instruct-GGUF/resolve/main/Qwen3VL-{0}-Instruct-Q4_K_M.gguf"
MODELS = {"4B": HF.format("4B"), "8B": HF.format("8B")}
LANG = {"ukr": "українською мовою", "rus": "на русском языке"}

SYSTEM = """Ти стискаєш навчальний матеріал у короткий конспект. Пиши {lang}, тією ж мовою, що й вихідний текст.
Правила:
- лише факти з тексту, нічого не додавай і не пояснюй від себе;
- числа, IP-адреси, порти, назви обладнання переписуй без змін;
- прибирай вступні слова, повтори та очевидне; короткі фрази замість довгих речень;
- кожне попередження про небезпеку або заборону зберігай повністю, тип important;
- терміни: тип definition, елемент у вигляді "Термін — пояснення";
- нумерований порядок дій: тип steps, один елемент на кожен крок, кількість і порядок кроків не змінюй, без номерів;
- переліки: тип list; решта: тип text, 1-2 короткі речення;
- title заповнюй лише якщо в тексті є підзаголовок (рядок з ##), інакше порожній рядок;
- виправляй явні помилки розпізнавання у звичайних словах, але не в числах і назвах."""

SCHEMA = {"type": "object", "required": ["blocks"], "properties": {"blocks": {
    "type": "array", "minItems": 1, "maxItems": 14, "items": {
        "type": "object", "required": ["type", "title", "items"], "properties": {
            "type": {"enum": ["text", "definition", "list", "steps", "important"]},
            "title": {"type": "string"},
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
        mark = {"heading": "## ", "item": "- "}
        n, src = 0, []
        for e in els:
            n = n + 1 if e.kind == "step" else 0
            src.append((f"{n}. " if n else mark.get(e.kind, "")) + e.text)
        msgs = [{"role": "system", "content": SYSTEM.format(lang=LANG[self.lang])},
                {"role": "user", "content": f"Розділ: {title}\n\n" + "\n".join(src)}]
        for _ in range(2):
            if self.stop():
                raise InterruptedError
            try:
                txt = self.ask(msgs)
                blocks = [Block(b["type"], [i.strip() for i in b["items"] if i.strip()], b["title"].strip())
                          for b in json.loads(txt)["blocks"]]
            except (ValueError, KeyError, OSError):
                return None
            blocks = [b for b in blocks if b.items]
            ok, back = verify(els, blocks)
            if ok:
                if back:
                    blocks.append(Block("list", back))
                return blocks
            msgs += [{"role": "assistant", "content": txt}, {"role": "user", "content":
                     "Помилка: змінені числа, додано зайве або змінена кількість кроків. Перепиши строго за текстом."}]
        return None

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(10)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.log.close()
