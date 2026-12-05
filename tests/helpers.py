from __future__ import annotations

import contextlib
from pathlib import Path

from nexxml.keys import check_digit


def make_key(number: int = 1, model: str = "65", cnpj: str = "11222333000181", period: str = "2608", uf: str = "23") -> str:
    base = f"{uf}{period}{cnpj}{model}001{number:09d}1{number:08d}"
    assert len(base) == 43
    return base + str(check_digit(base))


def nfce_xml(key: str, total: str = "123.45", status: str = "100") -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe><infNFe Id="NFe{key}" versao="4.00">
    <ide><mod>65</mod><serie>1</serie><nNF>{int(key[25:34])}</nNF><dhEmi>2026-08-14T10:22:31-03:00</dhEmi></ide>
    <emit><CNPJ>{key[6:20]}</CNPJ><xNome>Loja Exemplo LTDA</xNome></emit>
    <dest><CPF>12345678909</CPF></dest>
    <total><ICMSTot><vNF>{total}</vNF></ICMSTot></total>
  </infNFe></NFe>
  <protNFe versao="4.00"><infProt><chNFe>{key}</chNFe><cStat>{status}</cStat><xMotivo>Autorizado o uso da NF-e</xMotivo><nProt>123456789012345</nProt></infProt></protNFe>
</nfeProc>""".encode()


class FakeLocator:
    def __init__(self, page: "FakePage", selector: str):
        self.page = page
        self.selector = selector

    def wait_for(self, **_kwargs):
        return None

    def fill(self, value, **_kwargs):
        self.page.field_value = value if not self.page.mangle_field else value[:-1]

    def input_value(self, **_kwargs):
        return self.page.field_value

    def click(self, **_kwargs):
        self.page.clicks.append(self.selector)


class FakeDownload:
    def __init__(self, payload: bytes):
        self.payload = payload

    def save_as(self, path):
        Path(path).write_bytes(self.payload)


class _Pending:
    def __init__(self, value):
        self.value = value


class FakePage:
    """Simula o portal: cada consulta consome o próximo resultado da fila."""

    def __init__(self, outcomes: list[str | None], payloads: dict[str, bytes] | None = None, mangle_field: bool = False):
        self.outcomes = list(outcomes)
        self.payloads = payloads or {}
        self.mangle_field = mangle_field
        self.field_value = ""
        self.clicks: list[str] = []
        self.gotos = 0
        self.current: str | None = None

    def goto(self, *_args, **_kwargs):
        self.gotos += 1
        self.current = None

    def locator(self, selector):
        return FakeLocator(self, selector)

    def evaluate(self, _script):
        if self.current is None:
            self.current = self.outcomes.pop(0) if self.outcomes else None
        return self.current

    @contextlib.contextmanager
    def expect_download(self, **_kwargs):
        payload = self.payloads.get(self.field_value)
        if payload is None:
            raise TimeoutError("sem download")
        yield _Pending(FakeDownload(payload))


def fake_factory(page: FakePage):
    @contextlib.contextmanager
    def factory(_options, _log):
        yield page

    return factory


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.slept = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.slept += seconds
