#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Проверка внутренних markdown-ссылок в docs/.

В отличие от наивной реализации, здесь выход за корень docs/ считается
ошибкой: именно так ссылка '../../мир/x.md' из docs/справка/ проходит
проверку, но ломается в mkdocs.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "docs"
FILES = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.md")}


def resolve(src: str, link: str):
    """Вернуть (путь, ошибка). Ошибка не None, если ссылка выше корня."""
    link = link.split("#")[0].strip()
    if not link or link.startswith(("http", "mailto", "tel")):
        return None, None

    parts = src.split("/")[:-1]  # каталог исходного файла
    for seg in link.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if not parts:
                return None, "выход за корень docs/"
            parts.pop()
        else:
            parts.append(seg)

    return "/".join(parts), None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    bad = []

    for src in sorted(FILES):
        text = (ROOT / src).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", line):
                link = m.group(1)
                if not link.endswith(".md"):
                    continue

                target, err = resolve(src, link)
                if err:
                    bad.append(f"{src}:{lineno}  {link}  ->  {err}")
                elif target not in FILES and (target + "/index.md") not in FILES:
                    bad.append(f"{src}:{lineno}  {link}  ->  нет файла {target}")

    for line in bad:
        print(line)

    if bad:
        print(f"\nБИТЫХ ССЫЛОК: {len(bad)}")
        return 1

    print("ВСЕ ССЫЛКИ ОК")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())