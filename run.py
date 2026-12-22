"""Запуск окна; с ключом --cli работает без окна (для автоматической проверки сборки)."""
import multiprocessing
import sys


def cli(argv):
    import argparse
    import json
    import traceback
    from pathlib import Path

    from dlvkonspekt import llm, pipeline
    a = argparse.ArgumentParser()
    a.add_argument("photos", nargs="*")
    a.add_argument("--out", required=True)
    a.add_argument("--model", choices=list(llm.MODELS))
    a.add_argument("--download", action="store_true")
    a.add_argument("--title", default="")
    o = a.parse_args(argv)
    out = Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        if o.download and o.model and not llm.model_path(o.model).exists():
            llm.download(o.model)
        r = pipeline.make(o.photos, out, o.title, model=o.model)
        r["doubts"] = [[d.photo, d.token, d.reason] for d in r["doubts"]]
        r["sections"] = [[s.title, [[b.kind, b.title, b.items, [c[4] for c in b.cells]] for b in s.blocks]]
                         for s in r["sections"]]
        (out / "result.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    except Exception:
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if "--cli" in sys.argv:
        sys.exit(cli([x for x in sys.argv[1:] if x != "--cli"]))
    from dlvkonspekt.ui import main
    main()
