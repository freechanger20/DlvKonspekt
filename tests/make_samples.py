"""Делает «фото» печатных страниц с вымышленными данными (адреса 192.0.2.x, 198.51.100.x, 203.0.113.x)."""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
F = str(ROOT / "dlvkonspekt" / "fonts" / "LiberationSans-%s.ttf")
W, H, M = 2480, 3508, 190

P1 = [
    ("h", "Навчальний комплект НК-1. Загальні відомості"),
    ("p", "Навчальний комплект НК-1 — це переносний набір мережевого обладнання, призначений для швидкого розгортання "
          "локальної мережі в польових умовах. Слід зазначити, що комплект може використовуватися як на заняттях, так і "
          "під час практичних тренувань. До складу комплекту входять маршрутизатор, комутатор на 24 порти, "
          "VoIP-шлюз та блок безперебійного живлення."),
    ("p", "Час автономної роботи від батареї становить до 4 годин. Маса комплекту — 18 кг. Необхідно пам'ятати, що "
          "заборонено вмикати комплект без заземлення, оскільки це небезпечно для життя."),
    ("h2", "Розподіл портів комутатора:"),
    ("t", [["Порти", "VLAN", "Призначення", "IP-адреса шлюзу"], ["1–6", "10", "Телефонія", "192.0.2.1"],
           ["7–8", "20", "Відеоспостереження", "192.0.2.65"], ["9–16", "30", "Користувачі", "198.51.100.1"],
           ["Gi0/1", "—", "Trunk (усі послуги)", "203.0.113.254"]], [300, 260, 800, 740]),
]
P2 = [
    ("h", "Порядок розгортання комплекту"),
    ("s", "1. Заземлити комплект та перевірити надійність з'єднання."),
    ("s", "2. Підключити кабель живлення 220 В, після чого увімкнути перемикач на задній панелі."),
    ("s", "3. Дочекатися повного завантаження обладнання, що зазвичай займає близько 5 хвилин."),
    ("s", "4. З'єднати порт 2 маршрутизатора з портом Gi0/1 комутатора."),
    ("s", "5. Перевірити зв'язок зі шлюзом командою ping 192.0.2.1 з робочої станції."),
    ("h", "Налаштування VLAN на комутаторі"),
    ("p", "VLAN — це технологія логічного поділу однієї фізичної мережі на кілька ізольованих сегментів. Вона зменшує "
          "обсяг широкомовного трафіку та підвищує безпеку."),
    ("c", "configure terminal"), ("c", "vlan 10"), ("c", "interface range fa0/1-6"),
    ("c", "switchport access vlan 10"), ("c", "ip address 192.0.2.10 255.255.255.192"),
    ("h2", "Переваги використання VLAN:"),
    ("b", "ізоляція груп користувачів"), ("b", "спрощення адміністрування мережі"),
    ("b", "гнучке призначення портів"),
]
P3 = [
    ("h", "Подключение радиостанции к шлюзу"),
    ("p", "Радиостанция — это устройство для передачи речи и данных по радиоканалу. Следует отметить, что перед "
          "включением необходимо подключить антенну. Запрещается включать передатчик без антенны: это выводит из строя "
          "выходной каскад."),
    ("m", ""),
    ("p", "Рабочее напряжение составляет 12,6 В, ток потребления — не более 3,5 А. Канал управления использует порт "
          "8080 и адрес 198.51.100.77/26."),
]


def page(items):
    im = Image.new("L", (W, H), 252)
    d = ImageDraw.Draw(im)
    f = {k: ImageFont.truetype(F % v, s) for k, v, s in
         [("p", "Regular", 50), ("h", "Bold", 62), ("h2", "Bold", 50), ("t", "Regular", 46), ("tb", "Bold", 46)]}
    f["c"] = ImageFont.truetype(str(ROOT / "dlvkonspekt" / "fonts" / "LiberationMono-Regular.ttf"), 46)
    y = 200

    def wrap(t, font, w):
        out, cur = [], ""
        for x in t.split():
            if d.textlength((cur + " " + x).strip(), font=font) > w and cur:
                out.append(cur)
                cur = x
            else:
                cur = (cur + " " + x).strip()
        return out + [cur]

    for it in items:
        k = it[0]
        if k == "t":
            for r, row in enumerate(it[1]):
                x = M
                for c, t in enumerate(row):
                    d.rectangle((x, y, x + it[2][c], y + 84), outline=20, width=4)
                    d.text((x + 20, y + 16), t, font=f["tb" if r == 0 else "t"], fill=25)
                    x += it[2][c]
                y += 84
            y += 60
            continue
        if k == "m":                                   # таблица с объединёнными ячейками
            for x0, r0, x1, r1, t in [(0, 0, 500, 2, "Разъём"), (500, 0, 2100, 1, "Назначение"),
                                      (500, 1, 1200, 2, "Режим А"), (1200, 1, 2100, 2, "Режим Б"),
                                      (0, 2, 500, 3, "XS1"), (500, 2, 1200, 3, "Питание 12 В"), (1200, 2, 2100, 3, "Резерв"),
                                      (0, 3, 500, 4, "XS2"), (500, 3, 2100, 4, "Антенна, 50 Ом")]:
                d.rectangle((M + x0, y + r0 * 84, M + x1, y + r1 * 84), outline=20, width=4)
                d.text((M + x0 + 20, y + r0 * 84 + 16), t, font=f["t"], fill=25)
            y += 4 * 84 + 60
            continue
        font = f.get(k, f["p"])
        y += {"h": 40, "h2": 24}.get(k, 0)
        text = "• " + it[1] if k == "b" else it[1]
        for ln in wrap(text, font, W - 2 * M):
            d.text((M + (60 if k in "bsc" else 0), y), ln, font=font, fill=25)
            y += int(font.size * 1.42)
        y += {"p": 40, "h": 26, "h2": 20}.get(k, 4)
    return np.asarray(im)


def shoot(pg, seed):
    """Перспектива, наклон, тень, шум, лёгкая нерезкость, JPEG."""
    rng = np.random.default_rng(seed)
    pw, ph = 3000, 4000
    q = np.float32([[230, 190], [2790, 120], [2870, 3830], [150, 3780]]) + rng.uniform(-50, 50, (4, 2)).astype(np.float32)
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [W, 0], [W, H], [0, H]]), q)
    desk = np.full((ph, pw), 88, np.uint8)
    out = cv2.warpPerspective(pg, m, (pw, ph), dst=desk, borderMode=cv2.BORDER_TRANSPARENT, flags=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:ph // 8, 0:pw // 8].astype(np.float32) * 8
    shade = cv2.resize(0.62 + 0.36 * (xx / pw * 0.6 + yy / ph * 0.4), (pw, ph))
    img = cv2.GaussianBlur(out, (0, 0), 1.1).astype(np.float32) * shade + rng.normal(0, 4, (ph, pw))
    return cv2.cvtColor(np.clip(img, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate((P1, P2, P3), 1):
        cv2.imencode(".jpg", shoot(page(p), i), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(str(out / f"foto{i}.jpg"))
