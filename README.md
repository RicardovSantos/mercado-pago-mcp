<p align="center"><img src="docs/images/banner.svg" alt="mercado-pago-mcp" width="100%"></p>

<p align="center">
  <a href="https://github.com/RicardovSantos/mercado-pago-mcp/actions/workflows/ci.yml"><img src="https://github.com/RicardovSantos/mercado-pago-mcp/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776ab" alt="Python 3.12">
  <img src="https://img.shields.io/badge/licen%C3%A7a-MIT-green" alt="MIT">
</p>

Servidor [MCP](https://modelcontextprotocol.io) que deixa o Claude (ou qualquer cliente MCP) conferir o seu [Mercado Pago](https://www.mercadopago.com.br): Pix, cartão, assinaturas, pedidos, reembolsos, contestações e saldo. Inclui ferramentas de **teste** para simular o fluxo com dinheiro fictício.

Em produção ele **só lê**. Não existe ferramenta que cobre, reembolse, cancele ou transfira dinheiro real.

<p align="center"><img src="docs/images/fluxo-seguro.svg" alt="Leitura em produção, escrita só em conta de teste" width="90%"></p>

## Por que eu fiz este MCP

| Problema | Solução |
|---|---|
| Conferir Pix e cartão de contratos e testar cobranças sem gastar dinheiro de verdade dava trabalho. | Leitura completa com busca pela referência externa da cobrança, e ferramentas de teste que recusam a credencial de produção. |

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `testar_conexao`, `saldo` | Confere o token e mostra a conta e o saldo |
| `listar_pagamentos`, `ver_pagamento`, `resumo_periodo` | Pagamentos com filtros (status, método, referência), detalhe com taxas e totais do período |
| `ver_reembolsos`, `ver_contestacao`, `listar_pedidos`, `meios_de_pagamento`, `buscar_cliente` | Demais leituras |
| `listar_assinaturas`, `ver_assinatura` | Assinaturas no cartão e as últimas cobranças |
| `criar_usuario_de_teste` | Cria uma conta fictícia de teste |
| `criar_pix_de_teste` | Pix de teste (dinheiro fictício, de R$ 0,01 a R$ 100). Só com `MP_TEST_ACCESS_TOKEN` de uma conta de teste; recusa a credencial de produção |

`listar_pagamentos` aceita `ambiente="teste"` para consultar a conta de teste.

### Por que o Pix de teste é seguro

Antes de criar qualquer cobrança, `criar_pix_de_teste` consulta a conta dona do `MP_TEST_ACCESS_TOKEN` e só segue se o apelido começar com `TESTUSER` (o prefixo do token não distingue teste de produção). Também recusa token de teste igual ao de produção. Os testes automatizados cobrem esses casos.

## Começando

```bash
git clone https://github.com/RicardovSantos/mercado-pago-mcp
cd mercado-pago-mcp
cp .env.example .env        # preencha MP_ACCESS_TOKEN e MCP_SECRET
docker compose up --build   # ou: pip install -r requirements.txt && python -m app.server
```

Endpoint: `http://127.0.0.1:8000/<MCP_SECRET>/mcp`. Para expor na internet, coloque um proxy reverso com HTTPS na frente. No Claude: *Configurações → Conectores → Adicionar conector personalizado*. Clientes que enviam cabeçalho também podem usar `Authorization: Bearer <MCP_SECRET>`.

### Variáveis de ambiente

| Variável | Obrigatória | Onde obter / para quê |
|---|---|---|
| `MP_ACCESS_TOKEN` | **sim** | Mercado Pago → *Seu negócio → Configurações → Credenciais* → Access Token de produção. Guarde no painel de segredos do host, **nunca** no repositório |
| `MCP_SECRET` | **sim** | Segredo do endpoint, mínimo 24 caracteres. Gere com `python -c "import secrets;print(secrets.token_urlsafe(32))"`. Sem ele o servidor não sobe |
| `MP_TEST_ACCESS_TOKEN` | não | Access Token de uma conta de teste (apelido `TESTUSER...`), só para `criar_pix_de_teste` |
| `PORT` / `LOG_LEVEL` | não | Padrão `8000` / `INFO` |

## Testes

```bash
pip install -r requirements.txt pytest
python -m pytest -q
```

Os testes usam transporte HTTP simulado: não precisam de rede nem de token real. O CI roda testes e varredura de segredos (gitleaks) a cada push.

## Segurança e limitações

Veja [SECURITY.md](SECURITY.md). Em resumo: produção só em leitura, tokens mascarados e fora da URL, segredo obrigatório comparado em tempo constante, 404 para qualquer caminho sem o segredo, imagem sem root. Limitações assumidas: o segredo pode ir na URL (logs de proxy podem registrá-la), a proteção contra DNS rebinding do SDK está desligada, e não há TLS embutido.

## Licença

[MIT](LICENSE) · Ricardo Santos
