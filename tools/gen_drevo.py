#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Генератор карты зависимостей для docs/технологии/карта-зависимостей.md.

Строит граф по фактическим ссылкам в статьях:
  - «Стартовая точка» → что технология требует (ссылки на другие технологии);
  - «Чего не хватает» → на какие узкие места/технологии она упирается;
  - обратные рёбра → что данная технология открывает.

Запуск:  PYTHONUTF8=1 .venv/Scripts/python.exe tools/gen_drevo.py
"""
from __future__ import annotations

import collections
import pathlib
import posixpath
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent / "docs"
OUT = ROOT / "технологии" / "карта-зависимостей.md"

EXCLUDED_DIRS = {"проблемы", "мир", "справка", "templates", "css", "js"}
EXCLUDED_FILES = {
    "временная-лента.md",
    "в-разработке.md",
    "технологии/index.md",
    "технологии/древо.md",
    "технологии/карта-зависимостей.md",
}

LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")
BADGE = re.compile(r'<span class="badge ([^"]+)">([^<]*)</span>')
EPOCH_CLASSES = {"badge-sredne", "badge-drevne", "badge-novo", "badge-modern"}


def resolve(src: str, link: str) -> str | None:
    link = link.split("#", 1)[0].strip()
    if not link or link.startswith(("http://", "https://", "mailto:", "tel:")):
        return None
    base = posixpath.dirname(src)
    return posixpath.normpath(posixpath.join(base, link)) if base else posixpath.normpath(link)


def section(text: str, name: str) -> str:
    m = re.search(rf"^## {re.escape(name)}\s*$", text, re.MULTILINE)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def clean_title(title: str) -> str:
    """Убирает хвостовые скобки: «Пушки (литые орудия)» → «Пушки»."""
    return re.sub(r"\s+\([^)]*\)\s*$", "", title).strip()


def outrel(target: str) -> str:
    """Путь от docs/ к цели, но относительно выходной страницы (технологии/)."""
    return posixpath.relpath(target, "технологии")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    files = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.md"))

    tech: dict[str, dict] = {}
    for f in files:
        if f in EXCLUDED_FILES or f.startswith(tuple(d + "/" for d in EXCLUDED_DIRS)):
            continue
        if not f.endswith(".md"):
            continue
        if f.endswith("index.md") or f.endswith("индекс.md"):
            continue  # обзорные страницы-хабы, не технологии
        text = (ROOT / f).read_text(encoding="utf-8")
        title_m = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        title = clean_title(title_m.group(1) if title_m else f)

        badges = {cls: txt.strip() for cls, txt in BADGE.findall(text)}
        area = badges.get("badge-ru", "")
        epoch = next((badges[c] for c in EPOCH_CLASSES if c in badges), "")
        problem_badge = badges.get("badge-problem", "")

        start = section(text, "Стартовая точка")
        lacks = section(text, "Чего не хватает")

        def links(sec: str) -> list[str]:
            out = []
            for m in LINK.finditer(sec):
                t = resolve(f, m.group(2))
                if t and t.endswith(".md"):
                    out.append(t)
            return out

        requires = [t for t in links(start) if t in tech and t != f]
        blockers = [t for t in links(lacks) if t in files and t != f and (t in tech or t.startswith("проблемы/"))]
        tech[f] = {
            "title": title,
            "area": area,
            "epoch": epoch,
            "problem_badge": problem_badge,
            "requires": sorted(set(requires)),
            "blockers": sorted(set(blockers)),
        }

    enables: dict[str, set[str]] = collections.defaultdict(set)
    for src, info in tech.items():
        for dep in info["requires"]:
            enables[dep].add(src)

    problem_blocks: dict[str, set[str]] = collections.defaultdict(set)
    for src, info in tech.items():
        for b in info["blockers"]:
            if b.startswith("проблемы/"):
                problem_blocks[b].add(src)

    lines: list[str] = []
    lines.append("# Карта зависимостей")
    lines.append("")
    lines.append("> **Генерируется автоматически** скриптом `tools/gen_drevo.py`.")
    lines.append("> Не редактируй вручную — изменения потеряются при следующей генерации.")
    lines.append("")
    lines.append("Граф построен по фактическим ссылкам в статьях:")
    lines.append("")
    lines.append("- **Упоминается в «Стартовой точке»** — что автор статьи считает уже доступным. Это не строгая предпосылка: в прозе бывают исторические отступления.")
    lines.append("- **Ссылки из «Чего не хватает»** — узкие места и отсутствующие технологии, на которые статья ссылается.")
    lines.append("- **Обратные ссылки** — какие статьи ссылаются на эту технологию в «Стартовой точке».")
    lines.append("")
    lines.append("> Это карта ссылок, а не формальный граф «requires». Для курируемых цепочек см. [Технологическое древо](древо.md).")
    lines.append("")
    lines.append(f"**Технологий:** {len(tech)} · **упоминаний в «Стартовой точке»:** {sum(len(v['requires']) for v in tech.values())} · **ссылок из «Чего не хватает»:** {sum(len(v['blockers']) for v in tech.values())}")
    lines.append("")

    # 1. Стартовая точка
    lines.append("## Что упоминается в «Стартовой точке»")
    lines.append("")
    lines.append("| Технология | Метка | Упоминает |")
    lines.append("|---|---|---|")
    for f in sorted(tech):
        info = tech[f]
        req = ", ".join(f"[{tech[d]['title']}]({outrel(d)})" for d in info["requires"] if d in tech)
        if not req:
            continue
        lines.append(f"| [{info['title']}]({outrel(f)}) | {info['area']} | {req} |")
    lines.append("")

    # 2. «Чего не хватает»
    lines.append("## Ссылки из блока «Чего не хватает»")
    lines.append("")
    lines.append("| Технология | Узкие места / отсутствующие технологии |")
    lines.append("|---|---|")
    for f in sorted(tech):
        info = tech[f]
        if not info["blockers"]:
            continue
        parts = []
        for b in info["blockers"]:
            if b in tech:
                parts.append(f"[{tech[b]['title']}]({outrel(b)})")
            elif b.startswith("проблемы/"):
                label = pathlib.Path(b).stem.replace("не-", "Нет ").replace("-", " ")
                parts.append(f"[{label}]({outrel(b)})")
            else:
                parts.append(f"`{b}`")
        lines.append(f"| [{info['title']}]({outrel(f)}) | {' · '.join(parts)} |")
    lines.append("")

    # 3. Проблема -> блокирует
    lines.append("## Какое узкое место что блокирует")
    lines.append("")
    lines.append("| Узкое место | Блокирует технологии |")
    lines.append("|---|---|")
    for p in sorted(problem_blocks):
        label = pathlib.Path(p).stem.replace("не-", "Нет ").replace("-", " ")
        techs = ", ".join(f"[{tech[t]['title']}]({outrel(t)})" for t in sorted(problem_blocks[p]) if t in tech)
        lines.append(f"| [{label}]({outrel(p)}) | {techs} |")
    lines.append("")

    # 4. Обратные ссылки
    lines.append("## Кто ссылается на технологию")
    lines.append("")
    lines.append("| Технология | Упоминается в «Стартовой точке» этих статей |")
    lines.append("|---|---|")
    for f in sorted(tech):
        if not enables.get(f):
            continue
        info = tech[f]
        users = ", ".join(f"[{tech[t]['title']}]({outrel(t)})" for t in sorted(enables[f]) if t in tech)
        lines.append(f"| [{info['title']}]({outrel(f)}) | {users} |")
    lines.append("")

    # 5. Полный список
    lines.append("## Все технологии")
    lines.append("")
    lines.append("| Технология | Метка | Эпоха | Узкое место |")
    lines.append("|---|---|---|---|")
    for f in sorted(tech):
        info = tech[f]
        lines.append(f"| [{info['title']}]({outrel(f)}) | {info['area']} | {info['epoch']} | {info['problem_badge']} |")
    lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"written {OUT} ({len(tech)} technologies)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())