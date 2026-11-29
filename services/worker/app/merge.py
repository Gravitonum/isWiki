"""merge.py — git-операции для approve (см. page-editing-pipeline.md §5).

Изоляция через `git worktree` на base_commit, запись proposed_md,
merge в main, возврат merge_commit SHA.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import get_settings


class MergeConflict(Exception):
    """Конфликт при merge — правка не публикуется, автору предлагается освежить base."""

    def __init__(self, output: str):
        self.output = output
        super().__init__(f"merge conflict: {output[:200]}")


class BaseStale(Exception):
    """base_commit правки не совпадает с HEAD main — страница изменилась."""

    def __init__(self, current: str, base: str):
        self.current = current
        self.base = base
        super().__init__(f"base stale: head={current[:8]} base={base[:8] if base else '∅'}")


def _run(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, check=check,
    )


def _run_wt(wt: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(wt), *args],
        capture_output=True, text=True, check=check,
    )


def current_head(repo: Path) -> str | None:
    try:
        return _run(repo, "rev-parse", "HEAD").stdout.strip() or None
    except subprocess.CalledProcessError:
        return None


def merge_edit(*, page_path: str, proposed_md: str,
               base_commit: str | None, author_nickname: str,
               edit_id: int) -> str:
    """Мержит правку в main. Возвращает merge_commit SHA.

    Шаги (см. pipeline §5.1):
      1. worktree на base_commit (изолированно от main)
      2. записать proposed_md в docs/<...>.md
      3. commit в worktree (author=пользователь, committer=worker)
      4. merge --no-ff в main
      5. cleanup worktree
    """
    settings = get_settings()
    repo = Path(settings.repo_path)

    head = current_head(repo)
    if base_commit and head and base_commit != head:
        raise BaseStale(current=head, base=base_commit)

    # 1. worktree
    wt_parent = Path(tempfile.mkdtemp(prefix=f"merge-{edit_id}-"))
    wt = wt_parent / "wt"
    try:
        _run(repo, "worktree", "add", "--detach", str(wt),
             base_commit or "HEAD")
    except subprocess.CalledProcessError as e:
        shutil.rmtree(wt_parent, ignore_errors=True)
        raise MergeConflict(output=(e.stdout or "") + (e.stderr or ""))

    try:
        # 2. записать файл
        target = wt / page_path
        # defense-in-depth: путь обязан оставаться внутри docs/ (см. TM-008)
        docs_root = (wt / "docs").resolve()
        if not target.resolve().is_relative_to(docs_root):
            raise MergeConflict(output=f"path escapes docs/: {page_path}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(proposed_md, encoding="utf-8")

        # 3. commit в worktree
        _run_wt(wt, "add", "-A")
        _run_wt(wt, "commit", "-m", f"edit: {page_path} (#{edit_id})",
                "--trailer", f"Co-authored-by: {author_nickname} <noreply@iswiki.local>")

        # 4. merge --no-ff в main (HEAD worktree'а)
        wt_head = _run_wt(wt, "rev-parse", "HEAD").stdout.strip()
        try:
            _run(repo, "merge", "--no-ff", "--no-edit", wt_head)
        except subprocess.CalledProcessError as e:
            # конфликт — откатываем merge, main не трогаем
            _run(repo, "merge", "--abort", check=False)
            raise MergeConflict(output=(e.stdout or "") + (e.stderr or ""))

        merge_sha = _run(repo, "rev-parse", "HEAD").stdout.strip()
        return merge_sha
    finally:
        # 5. cleanup
        _run(repo, "worktree", "remove", "--force", str(wt), check=False)
        shutil.rmtree(wt_parent, ignore_errors=True)