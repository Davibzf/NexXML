from __future__ import annotations

import os

import pytest

tk = pytest.importorskip("tkinter")
pytestmark = pytest.mark.skipif(os.name != "nt" and not os.environ.get("DISPLAY"), reason="sem tela para abrir a janela")


def test_window_builds_and_validates_options(tmp_path, monkeypatch):
    from nexxml import app as appmod
    from nexxml.keys import parse_text
    from helpers import make_key

    monkeypatch.setattr(appmod.Settings, "load", classmethod(lambda cls, path=None: cls()))
    window = appmod.App()
    try:
        window.update_idletasks()
        window._set_key_list(parse_text(make_key(1)), "teste")
        assert window.keys_info_var.get().startswith("1 chave")
        window.output_var.set(str(tmp_path))
        window.normal_wait_var.set("abc")
        with pytest.raises(ValueError):
            window._job_options()
        window.normal_wait_var.set("30")
        options = window._job_options()
        assert options.normal_wait_seconds == 30 and options.browser == "auto"
    finally:
        window.destroy()
