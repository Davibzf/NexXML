# Arquitetura do NexXML

## Visão geral

```
Planilha/CSV/TXT ──► keys.py ──► lista de chaves válidas (DV e modelo 65)
                                       │
Janela (app.py) ── thread do lote ──► portal.py ──► Chrome/Edge (Playwright, visível)
       ▲                                │                 │
       │ fila de eventos                │                 └─► portal da SVRS
       │                                ▼
       └──────────────────────── state.py (status_nexxml.json)
                                        │
                     xmlcheck.py ◄──────┤ cada XML baixado é conferido
                                        ▼
                                  report.py ──► relatório .xlsx e .csv
```

## Fluxo de uma chave

1. Se o XML já existe na pasta (no formato novo ou no antigo) e confere com a chave, marca `BAIXADO` e segue sem consultar.
2. Se a chave foi `REJEITADO` antes, pula.
3. Espera o tempo entre consultas (a partir da segunda consulta do lote).
4. Abre o formulário, preenche a chave e confere se o campo ficou com os 44 dígitos.
5. Clica em consultar. Se o portal pedir certificado, o Windows mostra a janela e o usuário escolhe.
6. Observa a página a cada 250 ms por até 120 segundos:
   - botão de download → baixa como `.part`, confere e move para `AAAA-MM\<chave>-nfce.xml`;
   - "IP não autorizado" → espera `bloqueio × tentativa` e repete; na última tentativa, encerra o lote e deixa a nota `PENDENTE`;
   - "CNPJ base do certificado digital" → `REJEITADO`;
   - nada → erro, que conta como tentativa.
7. Erros de comunicação ou de XML contam como tentativa; depois da última, `FALHA`.

## Decisões

- **Navegador visível.** O portal exige certificado de cliente, e a escolha do certificado (e o PIN do A3) precisa ficar com o usuário.
- **Chrome ou Edge do sistema.** O instalador não leva navegador próprio: fica menor e usa a mesma lista de certificados do Windows.
- **Contexto novo a cada lote.** Nada de perfil persistente; cookies e sessão somem quando o lote termina.
- **Thread separada e fila de eventos.** A janela nunca trava; pausar, retomar e encerrar usam `threading.Event` e são checados a cada 250 ms.
- **Fluxo testável.** `PortalDownloader` recebe a página, o relógio e o `sleep` por injeção. Os testes usam um portal simulado e um relógio falso, e um teste de ponta a ponta usa o Chromium real contra um servidor local.

## Testes

| Arquivo | Cobre |
| --- | --- |
| `tests/test_keys_xml.py` | dígito verificador, leitura de xlsx/csv/txt, XML válido, chave errada, XML malicioso |
| `tests/test_portal_state.py` | sucesso, bloqueio de IP, certificado recusado, XML errado, campo divergente, retomada, trava, relatório |
| `tests/test_confinamento.py` | caminhos do status dentro da pasta, links simbólicos, retomada legítima, permissões |
| `tests/test_relatorio_autorizacao.py` | texto literal no relatório, datas e campos fora do leiaute, protocolo ausente, chave divergente, XML autorizado |
| `tests/test_e2e_portal.py` | Playwright real contra uma cópia local do portal |
| `tests/test_app_smoke.py` | a janela abre e valida as opções |
