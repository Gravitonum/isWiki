#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Проверка ссылок в СОБРАННОМ сайте (site/), а не в исходниках.

Ловит то, что не видит проверка markdown: ошибки преобразования
относительных путей, index.md -> /, якоря и т.п.
"""
import pathlib
import sys
import urllib.parse
from html.parser import HTMLParser

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"


class Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        for key, value in attrs:
            if key == "href" and value:
                self.links.append(value)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pages = list(SITE.rglob("*.html"))
    broken = []
    checked = 0

    for page in pages:
        parser = Collector()
        parser.feed(page.read_text(encoding="utf-8", errors="replace"))

        for raw in parser.links:
            if raw.startswith(("http://", "https://", "mailto:", "tel:", "#", "javascript:")):
                continue

            # Абсолютные пути сайта (например /isWiki/технологии/) разрешаются
            # веб-сервером от корня сайта, а не от файловой системы. Проверять
            # их локально бессмысленно — пропускаем.
            if raw.startswith("/"):
                continue

            target = urllib.parse.unquote(raw.split("#")[0].split("?")[0])
            if not target:
                continue

            resolved = (page.parent / target).resolve()
            checked += 1

            if resolved.is_dir():
                resolved = resolved / "index.html"
            elif resolved.suffix == "":
                resolved = resolved.with_suffix(".html")

            if not resolved.exists():
                rel = resolved.relative_to(SITE) if SITE in resolved.parents else resolved
                broken.append(f"{page.relative_to(SITE)}  ->  {raw}   (искал {rel})")

    for line in broken:
        print(line)

    print(f"\nПроверено ссылок: {checked}, страниц: {len(pages)}")
    if broken:
        print(f"БИТЫХ: {len(broken)}")
        return 1
    print("ВСЕ ССЫЛКИ В СОБРАННОМ САЙТЕ ОК")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())