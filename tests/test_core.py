"""Проверки без сети: python -m pytest tests"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dlvkonspekt import condense as c, layout, llm, docx_out  # noqa: E402
from dlvkonspekt.condense import Block  # noqa: E402
from dlvkonspekt.ocr import El  # noqa: E402
from dlvkonspekt.textfix import fix_ip, fix_word, ip_ok, is_cmd, unify  # noqa: E402


def T(rows, photo=1):
    return El("table", photo=photo, cells=[(r, r + 1, k, k + 1, t) for r, x in enumerate(rows) for k, t in enumerate(x)])


def test_words():
    assert fix_word("Сі0/1") == "Gi0/1" and fix_word("Gio/1") == "Gi0/1" and fix_word("Ға0/1") == "Ға0/1"
    assert fix_word("ІР-адреса") == "IP-адреса" and fix_word("шлюз") == "шлюз"
    assert fix_ip("192.О.2.l") == "192.0.2.1" and fix_ip("192.0,2.1") == "192.0.2.1"
    assert not ip_ok("192.0.2.300") and not ip_ok("192.0.2.1", "/40") and ip_ok("0.0.0.0", "/0")
    assert is_cmd("Router(config)#hostname R1") and is_cmd("show ip route") and not is_cmd("Показати маршрути")


def test_verify_blocks_changed_numbers():
    e = [El("para", "Шлюз має адресу 192.0.2.1 і маску 255.255.255.0.")]
    assert not c.verify(e, [Block("text", ["Шлюз має адресу 192.0.2.7"])])[0]
    ok, back = c.verify(e, [Block("text", ["Шлюз має адресу 192.0.2.1"])])
    assert ok and "255.255.255.0" in back[0]


def test_verify_blocks_swapped_numbers():
    ports = "Порт 1 має адресу 192.0.2.1, порт 2 має адресу 192.0.2.65."
    pack = "Час автономної роботи від батареї становить до 4 годин. Загальна маса комплекту становить 18 кг."
    link = "З'єднати порт 2 маршрутизатора з портом Gi0/1 комутатора."
    power = "Рабочее напряжение составляет 12,6 В, ток потребления не более 3,5 А."
    lan = "Маршрутизатор має 4 порти WAN і 24 порти LAN, вологість до 95 %, маса 3 кг."
    pairs = "Порти 1 і 2 мають адреси 192.0.2.1 і 192.0.2.2 відповідно."
    good = [(pairs, ["Порти 1 і 2 — адреси 192.0.2.1 і 192.0.2.2 відповідно"]), (lan, ["Порти: 24 LAN, 4 WAN", "Маса 3 кг, вологість до 95 %"]),
            (ports, ["Порт 1 — 192.0.2.1, порт 2 — 192.0.2.65"]),
            (ports, ["Порт 2: 192.0.2.65", "Порт 1: 192.0.2.1"]),
            (pack, ["Маса — 18 кг, автономна робота — до 4 годин"]), (pack, ["18 кг", "4 години"]),
            (link, ["Порт 2 маршрутизатора — порт Gi0/1 комутатора"]), (power, ["Ток до 3,5 А, напряжение 12,6 В"])]
    bad = [(pairs, ["Порт 1 — 192.0.2.2", "Порт 2 — 192.0.2.1"]), (lan, ["Порти: 4 LAN, 24 WAN"]), (lan, ["Маса 95 кг, вологість до 3 %"]),
           (ports, ["Порт 1 має адресу 192.0.2.65, порт 2 має адресу 192.0.2.1"]),
           (ports, ["Порт 1: 192.0.2.65", "Порт 2: 192.0.2.1"]), (ports, ["Порт 1 — 192.0.2.1, порт 1 — 192.0.2.65"]),
           (pack, ["Маса — 4 кг", "Автономна робота — до 18 годин"]),
           (link, ["З'єднати порт Gi0/1 маршрутизатора з портом 2 комутатора"]),
           (power, ["Напряжение 3,5 В, ток 12,6 А"])]
    for s, items in good:
        assert c.verify([El("para", s)], [Block("list", items)])[0], items
    for s, items in bad:
        assert not c.verify([El("para", s)], [Block("list", items)])[0], items


def test_verify_returns_lost_warning():
    e = [El("para", "Комплект переносний. Заборонено вмикати комплект без заземлення.")]
    for bad in ("Комплект переносний", "Вмикати комплект із заземленням"):
        ok, back = c.verify(e, [Block("text", [bad])])
        assert ok and "Заборонено" in back[0]
    assert c.verify(e, [Block("important", ["Заборонено вмикати комплект без заземлення"])]) == (True, [])


def test_arrange():
    r = c.arrange([Block("list", ["Маса 18 кг", "Заборонено вмикати без заземлення"])], ["НК-1 — набір обладнання"])
    assert [b.kind for b in r] == ["definition", "list", "important"]


def test_clean_model_answer():
    e = [El("para", "Комплект є переносним набором. Маса комплекту становить 18 кг.")]
    r = c.clean(e, [Block("definition", ["Комплект — переносний набір", "Маса — 18 кг"]),
                    Block("important", ["Заборонено переносити комплект"]), Block("list", ["Маса — 18 кг"])])
    assert [(b.kind, b.items) for b in r] == [("definition", ["Комплект — переносний набір"]), ("text", ["Маса — 18 кг"])]


def test_verify_short_forms():
    e = [El("para", "Уменьшить ток заряда в два раза. Хранить батарею при температуре от 0 до 25 градусов.")]
    assert c.verify(e, [Block("list", ["ток заряда уменьшить в 2 раза", "хранить при 0–25 °C"])]) == (True, [])
    assert not c.verify(e, [Block("list", ["хранить при 0–35 °C"])])[0]
    assert not c.verify(e, [Block("list", ["хранить АКБ при 0–25 °C"])])[0]


def test_two_warnings_both_kept():
    a, b = "Заборонено вмикати комплект без заземлення.", "Заборонено вмикати комплект без нагляду інструктора."
    e = [El("para", a + " " + b)]
    m = [Block("important", ["Заборонено вмикати комплект без заземлення"])]
    ok, back = c.verify(e, m)
    assert ok and back == [b]
    assert len(c.arrange(m, back)[-1].items) == 2


def test_unify():
    f = unify(["НК-1 є", "НК-1", "HK-1 тут"])
    assert f("HK-1 і IP") == "НК-1 і IP"


def test_steps_count():
    e = [El("step", "Заземлити комплект"), El("step", "Увімкнути комплект")]
    assert not c.verify(e, [Block("steps", ["Заземлити та увімкнути комплект"])])[0]


def test_table_conflict():
    notes = []
    a = T([["Порт", "Мережа"], ["1", "192.0.2.1"], ["2", "192.0.2.5"]])
    b = T([["Порт", "Мережа"], ["1", "192.0.2.9"], ["2", "192.0.2.5"], ["3", "192.0.2.6"]], 2)
    s = c.merge([[El("heading", "Порти"), a], [El("heading", "Порти"), b]], notes)
    assert len(s) == 1 and len(s[0].els) == 1
    g = c.grid(s[0].els[0])
    assert g[1][1] == "192.0.2.1 / 192.0.2.9" and g[3] == ["3", "192.0.2.6"] and len(notes) == 1


def test_layout_all_text_once(tmp_path):
    import pdfplumber
    secs = []
    for i in range(14):
        s = c.Section(f"Розділ {i}")
        s.blocks = [Block("definition", [f"Термін{i}a — " + "пояснення терміна " * 9]), Block("sub", title=f"Підрозділ{i}"),
                    Block("list", [f"пункт{i}x{k} опис" for k in range(6)]), Block("important", [f"Увага{i}! Не торкатися"]),
                    Block("commands", [f"interface vlan{i}00"])]
        if i % 3 == 0:
            s.blocks.append(Block("table", cells=T([["Порт", "Призначення", "Адреса", "Примітка"]] +
                            [[f"к{i}x{k}", "Відеоспостереження та телефонія", "255.255.255.255", "довга примітка до рядка"]
                             for k in range(70 if i == 6 else 8)]).cells))
        secs.append(s)
    m = layout.Maker("Перевірка", secs, "ukr", ["255.255.255.255"])
    cols, fs, n = m.save(tmp_path / "a.pdf")
    with pdfplumber.open(tmp_path / "a.pdf") as p:
        assert len(p.pages) == n
        txt = " ".join(x.extract_text() for x in p.pages)
        for x in p.pages:
            for w in x.extract_words():
                assert w["x1"] <= x.width - 15 and w["bottom"] <= x.height and w["top"] >= 0
    for i in range(14):
        assert txt.count(f"Термін{i}a") == 1 and txt.count(f"Підрозділ{i}") >= 1
        for k in range(6):
            assert txt.count(f"пункт{i}x{k} ") == 1
    for k in range(70):
        assert txt.count(f"к6x{k} ") == 1
    docx_out.save(tmp_path / "a.docx", "Перевірка", secs, "ukr", ["255.255.255.255"], cols, fs)


def test_llm_client(monkeypatch):
    replies = [{"blocks": [{"type": "text", "items": ["Маса 99 кг"]}]},
               {"blocks": [{"type": "text", "items": ["Маса комплекту 18 кг"]}]}]

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            b = json.dumps({"choices": [{"message": {"content": json.dumps(replies.pop(0))}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    m = llm.LLM.__new__(llm.LLM)
    m.lang, m.port, m.stop = "ukr", s.server_port, lambda: False
    r = m.condense("Розділ", [El("para", "Загальна маса комплекту становить 18 кг.")])
    assert r[0].items == ["Маса комплекту 18 кг"] and not replies
    s.shutdown()
