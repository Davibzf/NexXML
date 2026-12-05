# Como contribuir

1. Crie um ambiente com Python 3.11 e instale `requirements-dev.txt`.
2. Rode os testes antes de abrir o pull request:
   ```powershell
   python -m pytest
   ```
3. Nunca coloque chaves de acesso reais, XMLs de clientes, CNPJs reais ou certificados em issues, testes ou commits. Use `tests/helpers.py` para gerar chaves fictícias válidas.
4. Mudanças no fluxo do portal precisam de teste com o portal simulado (`tests/helpers.py`) e, se possível, no teste de ponta a ponta.
5. Para publicar uma versão, aumente `__version__` em `nexxml/__init__.py`, atualize o `CHANGELOG.md` e o `docs/RELEASE_NOTES.md`.
