"""Download dos XMLs de NFC-e pelo portal público da SVRS.

O navegador abre visível e num contexto novo, sem perfil, cookies ou
sessão salvos. A escolha do certificado e o PIN acontecem na janela nativa
do Windows, sob controle do usuário. O programa só preenche a chave, clica
em consultar e salva o XML que o portal entrega.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, ContextManager, Iterator

from .state import (
    DOWNLOADED,
    FAILED,
    PENDING,
    REJECTED,
    StateStore,
    expected_files,
    is_inside,
    make_private_dir,
    restrict_permissions,
)
from .xmlcheck import NfceSummary, XmlCheckError, check_file

PORTAL_URL = "https://dfe-portal.svrs.rs.gov.br/NfceSSL/DownloadXmlDfe"
KEY_SELECTOR = "#frmDownloadXmlDfe #ChaveAcessoDfe"
CONSULT_SELECTOR = "#frmDownloadXmlDfe button[type='submit']"
DOWNLOAD_SELECTOR = "#btnExportar"
IP_BLOCKED_TEXT = "ip nao autorizado"
CERTIFICATE_MISMATCH_TEXT = "cnpj base do certificado digital"

READY = "DOWNLOAD_READY"
IP_BLOCKED = "IP_BLOCKED"
CERTIFICATE_MISMATCH = "CERTIFICATE_MISMATCH"

OUTCOME_SCRIPT = f"""
() => {{
    const normalize = (value) => (value || "")
        .normalize("NFD")
        .replace(/[\\u0300-\\u036f]/g, "")
        .toLowerCase();
    const text = normalize(document.body?.innerText);
    if (document.querySelector({DOWNLOAD_SELECTOR!r})) return {READY!r};
    if (text.includes({IP_BLOCKED_TEXT!r})) return {IP_BLOCKED!r};
    if (text.includes({CERTIFICATE_MISMATCH_TEXT!r})) return {CERTIFICATE_MISMATCH!r};
    return null;
}}
"""

NAVIGATION_TIMEOUT_MS = 30_000
FIELD_TIMEOUT_MS = 20_000
CLICK_TIMEOUT_MS = 15_000
DOWNLOAD_TIMEOUT_MS = 20_000
OUTCOME_TIMEOUT_S = 120
POLL_S = 0.25

BROWSER_CHANNELS = {"auto": ("chrome", "msedge"), "chrome": ("chrome",), "msedge": ("msedge",)}
BROWSER_NAMES = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}


class DownloadError(RuntimeError):
    """Falha de uma consulta. A mensagem não traz dados sensíveis."""


class BrowserUnavailable(RuntimeError):
    """Nenhum navegador compatível pôde ser aberto."""


def normalize_portal_text(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    return "".join(char for char in text if unicodedata.category(char) != "Mn").lower()


def classify_portal_text(value: object) -> str | None:
    text = normalize_portal_text(value)
    if IP_BLOCKED_TEXT in text:
        return IP_BLOCKED
    if CERTIFICATE_MISMATCH_TEXT in text:
        return CERTIFICATE_MISMATCH
    return None


def target_path(output_dir: Path, key: str) -> Path:
    """XML organizado por competência: <pasta>/AAAA-MM/<chave>-nfce.xml."""
    return output_dir / expected_files(key)[0]


def existing_files(output_dir: Path, key: str) -> list[Path]:
    """Caminhos onde o XML pode já estar, incluindo o nome da versão anterior."""
    return [output_dir / name for name in expected_files(key)]


def _downloaded_message(base: str, summary: NfceSummary) -> str:
    """Mensagem do status: conferência estrutural e, se faltar, o motivo de não ser autorizado."""
    if summary.authorization_problem:
        return f"{base} Atenção: {summary.authorization_problem}."
    return f"{base} Protocolo de autorização presente e da mesma chave."


@dataclass(frozen=True)
class JobOptions:
    output_dir: Path
    normal_wait_seconds: int = 40
    ip_wait_seconds: int = 60
    query_retries: int = 3
    browser: str = "auto"

    def validated(self) -> "JobOptions":
        if self.normal_wait_seconds < 0 or self.normal_wait_seconds > 3600:
            raise ValueError("A espera entre consultas deve ficar entre 0 e 3600 segundos.")
        if self.ip_wait_seconds < 1 or self.ip_wait_seconds > 7200:
            raise ValueError("A espera após bloqueio deve ficar entre 1 e 7200 segundos.")
        if self.query_retries < 1 or self.query_retries > 10:
            raise ValueError("As tentativas por chave devem ficar entre 1 e 10.")
        if self.browser not in BROWSER_CHANNELS:
            raise ValueError("Navegador desconhecido.")
        return self


@dataclass(frozen=True)
class Event:
    kind: str  # log, item, finished, fatal
    message: str
    index: int = 0
    total: int = 0
    key: str = ""
    status: str = ""


PageFactory = Callable[[JobOptions, Callable[[str], None]], ContextManager[Any]]


@contextlib.contextmanager
def playwright_page(options: JobOptions, log: Callable[[str], None]) -> Iterator[Any]:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - só sem dependências instaladas
        raise BrowserUnavailable("Falta instalar as dependências do NexXML.") from exc

    with sync_playwright() as playwright:
        browser = None
        problems: list[str] = []
        for channel in BROWSER_CHANNELS[options.browser]:
            try:
                browser = playwright.chromium.launch(channel=channel, headless=False)
                log(f"{BROWSER_NAMES[channel]} aberto numa janela limpa, sem perfil salvo.")
                break
            except PlaywrightError:
                problems.append(BROWSER_NAMES[channel])
        if browser is None:
            raise BrowserUnavailable(
                f"Não consegui abrir {' nem '.join(problems)}. Confira se o navegador está instalado e atualizado."
            )
        context = browser.new_context(accept_downloads=True, locale="pt-BR")
        try:
            yield context.new_page()
        finally:
            with contextlib.suppress(Exception):
                context.close()
            with contextlib.suppress(Exception):
                browser.close()


class _StopBatch(Exception):
    """Encerra o lote sem marcar o item atual como falha."""


class PortalDownloader:
    def __init__(
        self,
        keys: list[str],
        options: JobOptions,
        state: StateStore,
        emit: Callable[[Event], None],
        page_factory: PageFactory = playwright_page,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.keys = keys
        self.options = options.validated()
        self.state = state
        self.emit = emit
        self.page_factory = page_factory
        self._sleep = sleep
        self._clock = clock
        self._stop = threading.Event()
        self._running = threading.Event()
        self._running.set()
        self._index = 0

    # Controles chamados pela interface -------------------------------------------------
    def pause(self) -> None:
        if self._running.is_set():
            self._running.clear()
            self._log("Pausado. O navegador continua aberto.")

    def resume(self) -> None:
        if not self._running.is_set():
            self._running.set()
            self._log("Retomado.")

    def stop(self) -> None:
        self._stop.set()
        self._running.set()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    # Utilidades ---------------------------------------------------------------------------
    def _log(self, message: str) -> None:
        self.emit(Event("log", message, self._index, len(self.keys)))

    def _item(self, key: str, status: str, message: str) -> None:
        self.emit(Event("item", message, self._index, len(self.keys), key, status))

    def _prefix(self) -> str:
        return f"{self._index}/{len(self.keys)}"

    def _await_resume(self) -> None:
        while not self._running.is_set() and not self._stop.is_set():
            self._running.wait(POLL_S)
        if self._stop.is_set():
            raise _StopBatch

    def _wait(self, seconds: float) -> None:
        deadline = self._clock() + seconds
        while True:
            self._await_resume()
            remaining = deadline - self._clock()
            if remaining <= 0:
                return
            self._sleep(min(POLL_S, remaining))

    def _wait_for_outcome(self, page: Any) -> str | None:
        deadline = self._clock() + OUTCOME_TIMEOUT_S
        while self._clock() < deadline:
            self._await_resume()
            try:
                outcome = page.evaluate(OUTCOME_SCRIPT)
            except Exception:  # navegação em andamento destrói o contexto do script
                outcome = None
            if outcome in (READY, IP_BLOCKED, CERTIFICATE_MISMATCH):
                return outcome
            self._sleep(POLL_S)
        return None

    # Fluxo -------------------------------------------------------------------------------
    def run(self) -> None:
        if not self.keys:
            self.emit(Event("fatal", "Nenhuma chave foi carregada."))
            return
        self.state.ensure(self.keys)
        self._log("Abrindo o navegador e carregando o portal da SVRS.")
        try:
            with self.page_factory(self.options, self._log) as page:
                queried_before = False
                for self._index, key in enumerate(self.keys, start=1):
                    self._await_resume()
                    if self._skip_if_done(key):
                        continue
                    if queried_before and self.options.normal_wait_seconds:
                        self._log(f"Aguardando {self.options.normal_wait_seconds}s antes da próxima consulta.")
                        self._wait(self.options.normal_wait_seconds)
                    self._download_one(page, key)
                    queried_before = True
        except _StopBatch:
            self.emit(Event("finished", "Lote encerrado. Na próxima vez, o NexXML continua dos itens que faltam.", self._index, len(self.keys)))
            return
        except BrowserUnavailable as exc:
            self.emit(Event("fatal", str(exc)))
            return
        self.emit(Event("finished", "Lote concluído.", len(self.keys), len(self.keys)))

    def _skip_if_done(self, key: str) -> bool:
        for path in existing_files(self.options.output_dir, key):
            if not path.exists():
                continue
            if not is_inside(self.options.output_dir, path):
                self._log(f"{self._prefix()}: {path.name} leva para fora da pasta de saída e foi ignorado.")
                continue
            try:
                summary = check_file(path, key)
            except XmlCheckError as exc:
                self._log(f"{self._prefix()}: o arquivo {path.name} não confere ({exc}); vou baixar de novo.")
                continue
            relative = path.relative_to(self.options.output_dir).as_posix()
            self.state.set(key, DOWNLOADED, _downloaded_message("Arquivo já existia e foi conferido.", summary), relative)
            self._item(key, DOWNLOADED, f"{self._prefix()}: já baixado ({relative}).")
            return True
        item = self.state.get(key)
        if item.status == REJECTED:
            self._item(key, REJECTED, f"{self._prefix()}: ignorado, o portal recusou antes: {item.message}")
            return True
        return False

    def _query(self, page: Any, key: str) -> str | None:
        page.goto(PORTAL_URL, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
        field = page.locator(KEY_SELECTOR)
        field.wait_for(state="visible", timeout=FIELD_TIMEOUT_MS)
        field.fill(key, timeout=CLICK_TIMEOUT_MS)
        if "".join(ch for ch in field.input_value(timeout=CLICK_TIMEOUT_MS) if ch.isdigit()) != key:
            raise DownloadError("O portal não confirmou os 44 dígitos no campo da chave; a consulta parou para não baixar nota errada.")
        self._log(f"{self._prefix()}: chave preenchida. Se o Windows pedir, escolha o certificado e digite o PIN.")
        page.locator(CONSULT_SELECTOR).click(timeout=CLICK_TIMEOUT_MS, no_wait_after=True)
        return self._wait_for_outcome(page)

    def _save_download(self, page: Any, key: str) -> tuple[Path, NfceSummary]:
        target = target_path(self.options.output_dir, key)
        make_private_dir(target.parent)
        if not is_inside(self.options.output_dir, target.parent):
            raise DownloadError("A pasta da competência leva para fora da pasta de saída; o XML não foi salvo.")
        temporary = target.with_name(f"{target.name}.{os.getpid()}.part")
        temporary.unlink(missing_ok=True)
        try:
            with page.expect_download(timeout=DOWNLOAD_TIMEOUT_MS) as pending:
                page.locator(DOWNLOAD_SELECTOR).click(timeout=CLICK_TIMEOUT_MS)
            pending.value.save_as(temporary)
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            raise DownloadError("O portal não entregou o XML em 20 segundos.") from exc
        try:
            summary = check_file(temporary, key)
        except XmlCheckError as exc:
            temporary.unlink(missing_ok=True)
            raise DownloadError(str(exc)) from exc
        restrict_permissions(temporary)
        os.replace(temporary, target)
        return target, summary

    def _download_one(self, page: Any, key: str) -> None:
        retries = self.options.query_retries
        for attempt in range(1, retries + 1):
            self._await_resume()
            self._log(f"{self._prefix()}: consultando {key} (tentativa {attempt} de {retries}).")
            try:
                outcome = self._query(page, key)
                if outcome == IP_BLOCKED:
                    if attempt == retries:
                        message = "O portal bloqueou o IP por excesso de consultas. Retome mais tarde."
                        self.state.set(key, PENDING, message)
                        self._item(key, PENDING, f"{self._prefix()}: {message}")
                        self._log("Lote encerrado para respeitar o limite do portal. Aumente a espera entre consultas.")
                        raise _StopBatch
                    wait = self.options.ip_wait_seconds * attempt
                    self._log(f"{self._prefix()}: o portal bloqueou o IP. Aguardando {wait}s antes de repetir.")
                    self._wait(wait)
                    continue
                if outcome == CERTIFICATE_MISMATCH:
                    message = "O CNPJ base do certificado não corresponde ao emitente ou destinatário da nota."
                    self.state.set(key, REJECTED, message)
                    self._item(key, REJECTED, f"{self._prefix()}: recusado pelo portal. {message}")
                    return
                if outcome != READY:
                    raise DownloadError("O portal não mostrou o botão de download nem uma resposta em 120 segundos.")
                target, summary = self._save_download(page, key)
                relative = target.relative_to(self.options.output_dir).as_posix()
                self.state.set(key, DOWNLOADED, _downloaded_message("XML baixado e conferido.", summary), relative)
                note = f" Atenção: {summary.authorization_problem}." if summary.authorization_problem else ""
                self._item(key, DOWNLOADED, f"{self._prefix()}: baixado ({relative}).{note}")
                return
            except _StopBatch:
                raise
            except Exception as exc:
                message = str(exc) if isinstance(exc, DownloadError) else f"Erro de comunicação: {type(exc).__name__}"
                if attempt == retries:
                    self.state.set(key, FAILED, message)
                    self._item(key, FAILED, f"{self._prefix()}: falhou. {message}")
                    return
                wait = self.options.ip_wait_seconds
                self._log(f"{self._prefix()}: {message} Tentando de novo em {wait}s.")
                self._wait(wait)
