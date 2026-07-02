# Sistema Financeiro Python

Sistema financeiro local em Python, pronto para VS Code e GitHub.

Ele inclui:

- Banco SQLite com contas, categorias, transacoes, orcamentos e auditoria.
- API REST JSON com CRUD usando apenas a biblioteca padrao do Python.
- CLI para inicializar banco, criar dados de exemplo e consultar relatorios.
- Autenticacao opcional por chave de API via `X-API-Key`.
- Relatorios de saldo, resumo, fluxo de caixa e acompanhamento de orcamentos.
- Configuracoes de VS Code para rodar, depurar e testar.

## Requisitos

- Python 3.10 ou superior.

Nao e necessario instalar pacotes para rodar a versao atual.

## Comecar no VS Code

Abra esta pasta no VS Code:

```powershell
code C:\Users\jonhs\Documents\Codex\2026-07-01\fa\financeiro-python
```

Opcional, mas recomendado:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

## Rodar

Inicialize o banco:

```powershell
python -m financeiro --db financeiro.db init
```

Crie dados de exemplo:

```powershell
python -m financeiro --db financeiro.db seed
```

Suba a API:

```powershell
python -m financeiro --db financeiro.db serve --host 127.0.0.1 --port 8000
```

Abra:

- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/accounts`
- `GET http://127.0.0.1:8000/categories`
- `GET http://127.0.0.1:8000/transactions`
- `GET http://127.0.0.1:8000/budgets`
- `GET http://127.0.0.1:8000/reports/summary`
- `GET http://127.0.0.1:8000/reports/cashflow?month=2026-07`
- `GET http://127.0.0.1:8000/reports/budgets?month=2026-07`

Tambem deixei exemplos em `docs/api.http` para usar com a extensao REST Client do VS Code.

## Testes

```powershell
python -m unittest discover -s tests
```

## CLI

Resumo:

```powershell
python -m financeiro --db financeiro.db summary
```

Fluxo de caixa:

```powershell
python -m financeiro --db financeiro.db cashflow --month 2026-07
```

Orcamentos:

```powershell
python -m financeiro --db financeiro.db budgets --month 2026-07
```

## Autenticacao opcional

```powershell
$env:FINANCE_API_KEY = "minha-chave-secreta"
python -m financeiro --db financeiro.db serve --api-key $env:FINANCE_API_KEY
```

Depois envie:

```powershell
curl.exe -H "X-API-Key: minha-chave-secreta" http://127.0.0.1:8000/accounts
```

## Subir para GitHub

Depois de criar um repositorio vazio no GitHub:

```powershell
git remote add origin https://github.com/SEU-USUARIO/sistema-financeiro-python.git
git branch -M main
git push -u origin main
```

## Estrutura

```text
financeiro/
  api.py        API REST JSON
  cli.py        Interface de linha de comando
  db.py         Schema e conexao SQLite
  services.py   Regras de negocio e relatorios
tests/
  test_smoke.py Testes de fluxo basico
docs/
  api.http      Exemplos de chamadas HTTP
```
