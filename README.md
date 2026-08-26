# Saldo Claro

Aplicativo de gerenciamento financeiro pessoal com persistência local, API REST, importação de extratos e dashboard responsivo.

## O que está implementado

- Contas correntes e cartões, com saldo calculado e campos preparados para limite, fechamento e vencimento.
- Categorias e beneficiários persistidos.
- Transações manuais, edição, exclusão com confirmação, listagem e filtros por texto, categoria, fonte e tipo.
- Importação de CSV e OFX em duas etapas: prévia e confirmação. Duplicidades são detectadas por data, valor, conta e descrição; o usuário pode ignorar ou forçar a importação.
- Dashboard com indicadores, mensal, semanal, categoria, fonte, ranking e heatmap de intensidade diária.
- Tema claro/escuro, layout desktop e mobile, valores em centavos e datas sem conversão de fuso.

## Arquitetura

O backend Flask expõe uma API REST e serve o frontend estático. SQLite é usado como banco relacional para a primeira versão, com migration SQL, índices e chaves estrangeiras. O acesso está isolado no módulo `app/__init__.py`, facilitando a troca por um adaptador PostgreSQL quando o aplicativo for publicado.

```
app/        API Flask e frontend
migrations/ esquema SQL versionado
sample/     extrato CSV de exemplo
tests/      teste de fluxo principal
```

## Executar localmente

Requer Python 3.11+.

```bash
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
python -m flask --app app run
```

Abra `http://localhost:5000`. Na primeira inicialização, o aplicativo cria dados demonstrativos para facilitar a avaliação. Eles podem ser removidos pela interface.

Para importar, use `sample/extrato.csv`, escolha uma conta, revise a prévia e confirme.

## Docker

```bash
docker compose up --build
```

O volume `finance_data` preserva o banco. Copie `.env.example` para `.env` e altere `SECRET_KEY` antes de publicar.

## Testes

```bash
pytest
```

## Segurança e limitações da versão 1

As entradas passam por validação no servidor e o banco usa queries parametrizadas. Não há autenticação nesta versão de uso pessoal local; antes de expor na internet, implemente autenticação, CSRF/sessões seguras, HTTPS, rate limiting e uma camada PostgreSQL apropriada.
