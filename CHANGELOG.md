# Changelog

## 2.0.0 (2026-12-05)

Reescrita completa a partir da versão interna 1.x.

- Nova identidade no padrão Bezratech: janela em creme e carvão com destaque coral, fontes Sora e Onest e ícone novo.
- Lista de chaves em `.xlsx`, `.csv` ou `.txt`, ou colada direto na janela.
- Dígito verificador e modelo 65 conferidos antes da consulta; chaves repetidas ignoradas.
- Chrome ou Edge, com escolha automática.
- XMLs organizados por competência (`AAAA-MM\<chave>-nfce.xml`); arquivos antigos `xmlDfe-<chave>.xml` são reconhecidos.
- Leitura segura do XML com `defusedxml` e conferência da chave também no protocolo.
- Espera crescente após bloqueio de IP; se persistir, o lote encerra e as notas ficam pendentes, sem virar falha.
- Relatório do lote em Excel e CSV com número, emissão, valor e total.
- Preferências salvas entre usos, sem nenhum segredo.
- Removidos os nomes de cliente e de arquivo que vinham preenchidos na versão interna.
- Testes automatizados (regras, portal simulado, navegador real contra cópia local do portal e janela) e instalador gerado pelo GitHub Actions.
