# Segurança

## Modelo de ameaça (resumo)

Em **produção** o servidor só lê (o cliente faz `GET`). A única escrita existente é para **contas fictícias de teste**: `criar_usuario_de_teste` e `criar_pix_de_teste`. Não existe ferramenta que cobre, reembolse, cancele ou transfira dinheiro real.

| Risco | Defesa |
|---|---|
| Acesso sem credencial | `MCP_SECRET` com no mínimo 24 caracteres; sem ele (e sem `MP_ACCESS_TOKEN`) o servidor **recusa subir**. Comparação em tempo constante (`hmac.compare_digest`) |
| Descoberta do endpoint | Qualquer caminho sem o segredo responde 404; `/health` devolve só status |
| Cobrança Pix criada com credencial real | `criar_pix_de_teste` só usa `MP_TEST_ACCESS_TOKEN`, recusa token igual ao de produção e **consulta a conta dona do token**: se o apelido não começar com `TESTUSER`, nada é criado. Valor limitado a R$ 0,01 a R$ 100. Coberto por testes |
| Cobrança duplicada | Cada Pix de teste leva `X-Idempotency-Key` único |
| Vazamento de token | Tokens só em variável de ambiente, fora da URL, e mascarados na saída e nos erros |
| Dados do pagador | O e-mail aparece; o CPF nunca é lido |
| Texto de terceiros virar instrução | Descrições e nomes vindos do Mercado Pago são tratados como dados |
| Container com privilégio demais | A imagem roda como usuário sem privilégios (uid 10001) |

## O que **não** está coberto

- O segredo vai na URL (`/<MCP_SECRET>/mcp`) por compatibilidade com clientes MCP que não enviam cabeçalho. Logs de proxy reverso podem registrar a URL: trate-a como senha e **não** a monitore em ferramentas externas. O cabeçalho `Authorization: Bearer` também é aceito e é preferível quando o cliente suporta.
- A proteção contra DNS rebinding do SDK está desligada (o servidor roda atrás de proxy com domínio próprio); o segredo é a defesa.
- Não há TLS embutido: use proxy reverso com HTTPS.
- Não há limite de requisições de entrada: use o do proxy.
- `criar_usuario_de_teste` usa o token de produção da sua aplicação para criar contas fictícias. Isso não movimenta dinheiro, mas o token de produção precisa ter essa permissão.
- O segredo é único e compartilhado, sem rotação automática. Para trocar, mude `MCP_SECRET` e reinicie.

## Reportar uma vulnerabilidade

Abra uma *security advisory* privada em **Security → Report a vulnerability** neste repositório. Não abra issue pública com detalhes de exploração.
