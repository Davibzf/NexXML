<p align="center"><img src="docs/brand.png" alt="NexXML: seus cupons fiscais em XML, sem digitar" width="100%"></p>

<p align="center">
  <a href="https://github.com/Davibzf/NexXML/releases/latest/download/NexXML-Setup.exe"><strong>Baixar para Windows</strong></a> ·
  <a href="https://www.bezratech.com.br/nexxml">Site</a> ·
  <a href="https://github.com/Davibzf/NexXML/releases">Versões</a> ·
  <a href="LICENSE">Licença MIT</a>
</p>

<p align="center">
  <a href="https://github.com/Davibzf/NexXML/actions/workflows/build.yml"><img src="https://github.com/Davibzf/NexXML/actions/workflows/build.yml/badge.svg" alt="Build e testes"></a>
  <img src="https://img.shields.io/badge/Python-3.11-3776AB" alt="Python 3.11">
  <img src="https://img.shields.io/badge/Playwright-1.55-2EAD33" alt="Playwright 1.55">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 e 11">
</p>

O **NexXML** baixa em lote os XMLs de **NFC-e** pelo portal público da **SVRS** (Sefaz Virtual do RS). Você entrega uma planilha com as chaves de acesso, escolhe a pasta e o certificado; ele consulta uma chave por vez, confere cada XML e, no fim, gera um relatório com número, data e valor de cada nota.

<p align="center"><img src="docs/screenshot.png" alt="Janela do NexXML com o lote em andamento: 31 baixados, 16 pendentes, 1 recusado" width="88%"></p>

## Baixar e usar

1. Baixe **[NexXML-Setup.exe](https://github.com/Davibzf/NexXML/releases/latest/download/NexXML-Setup.exe)** e instale. Não precisa de administrador.
2. Clique em **Selecionar** e escolha a lista de chaves (`.xlsx`, `.csv` ou `.txt`), ou use **Colar chaves**.
3. Escolha a **pasta dos XMLs** e clique em **Iniciar lote**.
4. O Chrome (ou o Edge) abre visível. Quando o Windows pedir, escolha o **certificado** e digite o PIN. O NexXML espera a resposta do portal e segue para a próxima chave.
5. Ao terminar, clique em **Gerar relatório** para ter a planilha do lote.

Precisa do Google Chrome ou do Microsoft Edge e de um certificado digital (A1 instalado no Windows ou A3 em token/cartão) com CNPJ base do emitente ou do destinatário das notas. O portal atende as NFC-e autorizadas pela SVRS: confira se a UF da empresa usa a SVRS.

## O que ele faz

- Lê as chaves de **qualquer coluna e aba** da planilha, aceita chaves com espaços ou pontos entre os blocos e ignora repetidas.
- Confere o **dígito verificador** e o **modelo 65** antes de consultar, para não gastar consulta com chave errada.
- Confere se o campo do portal recebeu os 44 dígitos antes de clicar em consultar.
- Confere a estrutura do XML baixado: precisa ser XML de verdade, ter a mesma chave no `infNFe` e no protocolo, e não pode ter DTD ou entidades. Também lê o protocolo: se faltar, for de outra chave ou não indicar uso autorizado (`cStat` 100 ou 150), a mensagem do lote e o relatório avisam. O NexXML não verifica a assinatura digital do XML nem a situação atual da nota na SEFAZ.
- Salva por competência: `2026-08\<chave>-nfce.xml`.
- **Retoma de onde parou.** O andamento fica em `status_nexxml.json` na pasta. Notas já baixadas são conferidas e puladas, inclusive as do formato antigo (`xmlDfe-<chave>.xml`).
- Respeita o limite do portal: espera configurável entre consultas, espera crescente após bloqueio de IP e, se o bloqueio persistir, encerra o lote sem marcar as notas como falha.
- **Pausar, retomar e encerrar** a qualquer momento, com o navegador aberto.
- **Relatório** em Excel e CSV com situação, número, série, emissão, valor e emitente, e o total baixado. Todo texto é gravado como literal, nunca como fórmula, e chave e CNPJ ficam como texto.

## Privacidade e segurança

- O navegador abre num contexto novo, sem perfil, cookies ou sessão salvos.
- O certificado e o PIN são escolhidos por você na janela do Windows. O NexXML não vê nem guarda nenhum dos dois.
- O arquivo de status guarda só chave, situação, arquivo e mensagem.
- As preferências (pasta e tempos) ficam em `%APPDATA%\NexXML\config.json`.

Detalhes em [SECURITY.md](SECURITY.md).

## Situações do lote

| Situação | O que significa |
| --- | --- |
| `BAIXADO` | XML salvo e com a estrutura conferida. A mensagem diz se o protocolo de autorização está presente e é da mesma chave. |
| `PENDENTE` | Ainda não consultado, ou o lote parou por bloqueio de IP. Entra no próximo lote. |
| `REJEITADO` | O portal recusou: o CNPJ base do certificado não é do emitente nem do destinatário. Não é consultado de novo. |
| `FALHA` | Não deu certo depois de todas as tentativas. Entra no próximo lote. |

## Rodar pelo código

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m nexxml
```

Testes:

```powershell
python -m pytest
```

O teste de ponta a ponta abre um Chromium contra uma cópia local e simplificada do portal. Ele roda quando a variável `NEXXML_E2E_CHROMIUM` aponta para o executável do navegador.

## Gerar o instalador

```powershell
.\installer\Build-Installer.ps1
```

Gera `output\NexXML-Setup.exe`, o ZIP portátil e o `SHA256SUMS.txt`. Precisa do [Inno Setup 6](https://jrsoftware.org/isinfo.php). Se houver certificado de assinatura de código configurado, o `NexXML.exe` e o instalador são assinados (Authenticode) antes de calcular as somas; sem ele, o build avisa e segue sem assinatura.

No GitHub Actions, todo push e pull request roda os testes e gera o instalador com permissão só de leitura. A release só é publicada por uma tag `v*` igual à versão de `nexxml/__init__.py`, num job separado que confere as somas antes de enviar. O que o responsável precisa configurar está em [SECURITY.md](SECURITY.md#publicação-e-assinatura).

## Estrutura

```
nexxml/
  keys.py      leitura das chaves, dígito verificador e modelo
  portal.py    fluxo no portal da SVRS com Playwright
  xmlcheck.py  validação segura do XML e resumo da nota
  state.py     status retomável, trava da pasta e pasta de saída
  report.py    relatório em Excel e CSV
  app.py       janela em Tkinter
tests/         regras, portal simulado, navegador real e janela
installer/     PyInstaller, Inno Setup e script de build
```

Mais detalhes em [docs/ARQUITETURA.md](docs/ARQUITETURA.md).

---

Feito por [Davi Bezerra Fraga](https://github.com/Davibzf) na [Bezratech](https://www.bezratech.com.br). O NexXML não é um produto oficial da SVRS nem da Receita: ele só automatiza o uso do portal público, com o certificado e a autorização de quem opera.
