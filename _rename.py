#!/usr/bin/env python3
import os, shutil

base = r'E:\\Projects\\isWiki\\docs'

# Rename transliterated to Cyrillic
replaces = [
    ("компьютеры/gen-ai.md", "компьютеры/генеративный-ai.md"),
    ("компьютеры/generative-ai.md", "компьютеры/генеративный-ai.md"),
    ("компьютеры/deep-learning.md", "компьютеры/глубокое-обучение.md"),
    ("компьютеры/transformer.md", "компьютеры/трансформер.md"),
    ("быт/shveinaya-mashina.md", "быт/швейная-машина.md"),
    ("химия/maslyanaya-zhivopis.md", "химия/масляная-живопись.md"),
    ("химия/sinteza-ammiaka.md", "химия/синтез-аммиака.md"),
    ("химия/plastmassy.md", "химия/пластмассы.md"),
    ("химия/zhazur.md", "химия/глазурь.md"),
]

# Only do what needs fixing
for old, new in replaces:
    old_path = os.path.join(base, old)
    new_path = os.path.join(base, new)
    if os.path.exists(old_path) and not os.path.exists(new_path):
        print(f'Renaming {old} -> {new}')
        os.rename(old_path, new_path)
    elif os.path.exists(old_path) and os.path.exists(new_path):
        print(f'Skipping {old} (already exists as {new})')
        # Remove duplicate if needed
        os.remove(old_path)
print('Rename complete.')

