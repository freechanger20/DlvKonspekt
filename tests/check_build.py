"""Проверяет результат готового exe на тестовых фото: python tests/check_build.py ПАПКА [model]"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
d = Path(sys.argv[1])
if (d / "error.txt").exists():
    sys.exit((d / "error.txt").read_text(encoding="utf-8"))
r = json.loads((d / "result.json").read_text(encoding="utf-8"))
txt = json.dumps(r["sections"], ensure_ascii=False)
print(json.dumps(r["sections"], ensure_ascii=False, indent=1))
print("страниц", r["pages"], "колонок", r["cols"], "шрифт", r["size"], "секунд", r["seconds"], "|", r["warn"])
print("проверить:", r["doubts"])
need = ["192.0.2.1", "192.0.2.65", "198.51.100.1", "203.0.113.254", "Gi0/1", "192.0.2.10 255.255.255.192", "220",
        "Заборонено", "interface range fa0/1-6"]
lost = [x for x in need if x.lower() not in txt.lower()]
assert not lost, f"потеряно: {lost}"
assert Path(r["pdf"]).stat().st_size > 5000 and Path(r["docx"]).stat().st_size > 5000
if "model" in sys.argv:
    assert r["model"], "модель не запустилась: " + r["warn"]
