"""safe_print bypasses self-referencing rich FileProxy on sys.stdout."""

import sys

from src.safe_print import safe_print


def test_safe_print_with_recursive_proxy(monkeypatch):
    # safe_print writes to sys.__stdout__ (real stream), bypassing proxy;
    # verify no RecursionError and text reaches the real stream.
    import io
    real = io.StringIO()
    monkeypatch.setattr(sys, "__stdout__", real)
    proxy_cls = type("FileProxy", (), {})
    proxy = proxy_cls()
    proxy.__dict__["_FileProxy__file"] = proxy
    monkeypatch.setattr(sys, "stdout", proxy)
    safe_print("brief body")
    assert "brief body" in real.getvalue()


def test_safe_print_sep_end(monkeypatch):
    import io
    real = io.StringIO()
    monkeypatch.setattr(sys, "__stdout__", real)
    safe_print("a", "b", sep="-", end="!")
    assert real.getvalue() == "a-b!"
