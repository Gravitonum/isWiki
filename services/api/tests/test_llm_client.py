"""Тесты переписывания .md-ссылок в fallback-сводке RAG."""
from app.rag.llm_client import rewrite_md_links


def test_relative_same_dir_link_becomes_absolute():
    out = rewrite_md_links("[Брожение](брожение.md)", "алкоголь/index")
    assert out == "[Брожение](/алкоголь/брожение/)"


def test_parent_dir_link_resolves():
    out = rewrite_md_links("[Проблема](../проблемы/не-чистых-культур.md)", "алкоголь/брожение")
    assert out == "[Проблема](/проблемы/не-чистых-культур/)"


def test_root_relative_link():
    out = rewrite_md_links("[Вино](/алкоголь/виноград-и-вино.md)", "алкоголь/index")
    assert out == "[Вино](/алкоголь/виноград-и-вино/)"


def test_non_md_links_untouched():
    src = "[Внешнее](https://example.com/x.md) и [анкор](#section)"
    assert rewrite_md_links(src, "алкоголь/index") == src