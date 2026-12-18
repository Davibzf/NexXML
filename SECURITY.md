# Segurança

## O que o NexXML guarda

| Item | Onde | Conteúdo |
| --- | --- | --- |
| XMLs | Pasta escolhida, em `AAAA-MM\<chave>-nfce.xml` | O XML entregue pelo portal |
| Status do lote | `status_nexxml.json` na mesma pasta | Chave, situação, arquivo, mensagem e data |
| Relatório | `relatorio_nexxml_*.xlsx` e `.csv` na mesma pasta | Dados da nota lidos do XML |
| Preferências | `%APPDATA%\NexXML\config.json` | Pasta, tempos de espera, tentativas e navegador |

Não guarda certificado, PIN, senha, cookie, perfil de navegador nem sessão. O navegador abre num contexto novo a cada lote e é fechado no fim.

## Proteções

- O certificado é escolhido na janela nativa do Windows. O programa não tem acesso à chave privada nem ao PIN.
- O XML é lido com `defusedxml`, com DTD proibido, limite de 5 MB e conferência da chave no `infNFe` e no protocolo. Arquivo que não confere é apagado e não substitui nada.
- O download é salvo como `.part` e só vira o arquivo final depois de conferido.
- O campo da chave no portal é conferido antes do clique em consultar, para não baixar nota errada.
- Uma trava na pasta impede dois lotes ao mesmo tempo no mesmo destino.
- O relatório grava todo texto como literal: no CSV, com apóstrofo antes de `=`, `+`, `-`, `@`, tabulação ou quebra de linha no início; no Excel, também como célula de texto. Número, série, CNPJ, protocolo e valor fora do formato do leiaute ficam em branco, e data de emissão inválida aparece como "Data inválida".
- "Conferido" quer dizer conferência estrutural. "Autorizado" quer dizer só que o protocolo dentro do XML está presente, é da mesma chave e tem `cStat` 100 ou 150. O NexXML não verifica a assinatura digital nem consulta se a nota foi cancelada depois.
- O status é gravado de forma atômica; se estiver corrompido, é guardado à parte e o lote recomeça a contagem sem perder os XMLs.
- O caminho de arquivo guardado no status não é confiado: o relatório e a retomada só leem `AAAA-MM/<chave>-nfce.xml` ou `xmlDfe-<chave>.xml` da própria chave, e recusam caminho absoluto, `..` ou link simbólico que leve para fora da pasta escolhida.
- O status, os XMLs, os relatórios e o backup do status corrompido guardam chaves completas. No Linux e no macOS são criados só com acesso do usuário (`0600`, e `0700` para as pastas que o NexXML cria). No Windows valem as permissões da pasta escolhida: prefira uma pasta dentro do seu perfil, sem compartilhamento.

## Publicação e assinatura

- O job que gera o instalador roda com `contents: read`. Só o job de publicação tem `contents: write`, e ele só roda em push de tag `v*` cuja versão bate com `nexxml/__init__.py`.
- As somas SHA-256 são calculadas sobre os arquivos finais (depois da assinatura) e conferidas de novo antes da publicação. Elas saem no mesmo canal da release: protegem contra download corrompido, não contra quem consiga alterar a release. A garantia de origem vem da assinatura Authenticode.
- Enquanto não houver certificado configurado, os executáveis saem sem assinatura e o Windows SmartScreen mostra "Editor desconhecido". O log do build avisa.

O responsável precisa configurar no repositório (Settings > Secrets and variables > Actions):

| Nome | Tipo | Conteúdo |
| --- | --- | --- |
| `NEXXML_SIGN_PFX_BASE64` | Secret | Certificado de assinatura de código (OV ou EV exportável) em `.pfx`, codificado em Base64 |
| `NEXXML_SIGN_PFX_PASSWORD` | Secret | Senha do `.pfx` |
| `NEXXML_SIGN_TIMESTAMP_URL` | Variable (opcional) | Servidor de carimbo de tempo RFC 3161 da autoridade certificadora; padrão `http://timestamp.digicert.com` |
| `NEXXML_REQUIRE_SIGNATURE` | Variable (recomendado) | `true` para que uma tag de versão falhe se o certificado faltar |

Recomendado também: proteger as tags `v*` (regra de tag no GitHub) para que só o responsável crie versões, e exigir revisão no ambiente de publicação. Certificado em token de hardware (EV) não funciona com `.pfx`; nesse caso a assinatura precisa de um serviço de assinatura remota ou de uma máquina do responsável.

## Limite do portal

O portal da SVRS bloqueia o IP quando há consultas demais. Por isso o NexXML espera 40 segundos entre consultas por padrão, aumenta a espera a cada bloqueio e encerra o lote se o bloqueio continuar. Diminuir esses tempos aumenta a chance de bloqueio.

## Relatar um problema

Abra uma issue sem dados de clientes, chaves reais ou XMLs. Para algo sensível, escreva para contato@bezratech.com.br.
