## NexXML 2.0.0

Baixe os XMLs de NFC-e em lote pelo portal da SVRS, com o seu certificado.

**Instalar:** baixe `NexXML-Setup.exe` abaixo e execute. Não precisa de administrador. Precisa do Google Chrome ou do Microsoft Edge.

**Novidades desta versão**

- Visual novo no padrão Bezratech.
- Lista de chaves em Excel, CSV ou TXT, ou colada na janela.
- Chaves com dígito verificador errado ou de outro modelo são separadas antes da consulta.
- XMLs organizados por mês e conferidos um a um.
- Espera crescente após bloqueio de IP, sem marcar notas como falha.
- Relatório do lote em Excel e CSV, com valor de cada nota e total.
- Retoma de onde parou, inclusive pastas da versão anterior.

**Conferir o download:** compare o SHA-256 do arquivo com o `SHA256SUMS.txt`.

```powershell
Get-FileHash .\NexXML-Setup.exe -Algorithm SHA256
```
