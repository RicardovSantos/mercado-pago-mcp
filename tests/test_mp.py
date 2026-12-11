"""Testes sem rede: o Mercado Pago é simulado com httpx.MockTransport."""
import asyncio
import json

import httpx
import pytest

from app import server
from app.mp import ErroMP, MercadoPago, _data
from app.seguranca import mascarar

TOKEN_PROD = "APP_USR-1111111111111111-prod-abcdef"
TOKEN_TESTE = "APP_USR-2222222222222222-test-abcdef"


def rodar(c):
    return asyncio.run(c)


class Falso:
    """Registra as chamadas e responde conforme o caminho."""

    def __init__(self, apelido="TESTUSER123"):
        self.chamadas = []
        self.apelido = apelido

    def handler(self, req: httpx.Request):
        self.chamadas.append((req.method, req.url.path, req.headers, req.content))
        if req.url.path == "/users/me":
            return httpx.Response(200, json={"id": 7, "nickname": self.apelido, "site_id": "MLB", "email": "conta@exemplo.com"})
        if req.url.path == "/v1/payments" and req.method == "POST":
            return httpx.Response(201, json={"id": 99, "status": "pending", "transaction_amount": 10.0,
                                             "external_reference": "ref-1",
                                             "point_of_interaction": {"transaction_data": {"qr_code": "000201-pix-de-teste"}}})
        if req.url.path == "/v1/payments/search":
            return httpx.Response(200, json={"results": [{"id": 1, "status": "approved", "transaction_amount": 5.0,
                                                          "payment_method_id": "pix", "date_created": "2026-01-02T10:00:00.000-03:00"}],
                                             "paging": {"total": 1}})
        return httpx.Response(404, json={"message": "nao"})


@pytest.fixture()
def ambiente(monkeypatch):
    prod, teste = Falso(apelido="vendedor_real"), Falso()
    monkeypatch.setattr(server, "TOKEN", TOKEN_PROD)
    monkeypatch.setattr(server, "TOKEN_TESTE", TOKEN_TESTE)
    monkeypatch.setattr(server, "mp", MercadoPago(TOKEN_PROD, transport=httpx.MockTransport(prod.handler)))
    monkeypatch.setattr(server, "mp_teste", MercadoPago(TOKEN_TESTE, transport=httpx.MockTransport(teste.handler)))
    return prod, teste


def posts(f):
    return [c for c in f.chamadas if c[0] == "POST"]


def test_pix_de_teste_funciona_com_conta_de_teste(ambiente):
    prod, teste = ambiente
    saida = rodar(server.criar_pix_de_teste(10, "comprador@exemplo.com", "ref-1"))
    assert "000201-pix-de-teste" in saida and "dinheiro fictício" in saida
    assert len(posts(teste)) == 1 and not posts(prod)
    assert posts(teste)[0][2].get("x-idempotency-key")  # evita cobrança em dobro


def test_pix_de_teste_recusa_conta_que_nao_e_de_teste(ambiente, monkeypatch):
    prod, _ = ambiente
    # a "credencial de teste" aponta, na verdade, para uma conta real (apelido sem TESTUSER)
    monkeypatch.setattr(server, "mp_teste", MercadoPago(TOKEN_TESTE, transport=httpx.MockTransport(prod.handler)))
    saida = rodar(server.criar_pix_de_teste(10, "comprador@exemplo.com"))
    assert saida.startswith("Erro:") and "não é de uma conta de teste" in saida
    assert not posts(prod)


def test_pix_de_teste_recusa_quando_token_de_teste_igual_ao_de_producao(ambiente, monkeypatch):
    prod, teste = ambiente
    monkeypatch.setattr(server, "TOKEN_TESTE", TOKEN_PROD)
    saida = rodar(server.criar_pix_de_teste(10, "comprador@exemplo.com"))
    assert saida.startswith("Erro:")
    assert not posts(prod) and not posts(teste)


def test_pix_de_teste_sem_credencial_de_teste(ambiente, monkeypatch):
    prod, _ = ambiente
    monkeypatch.setattr(server, "mp_teste", None)
    assert rodar(server.criar_pix_de_teste(10, "comprador@exemplo.com")).startswith("Erro:")
    assert not posts(prod)


@pytest.mark.parametrize("valor", [0, 0.001, 100.01, 5000, -3])
def test_pix_de_teste_respeita_limite_de_valor(ambiente, valor):
    _, teste = ambiente
    assert rodar(server.criar_pix_de_teste(valor, "comprador@exemplo.com")).startswith("Erro:")
    assert not posts(teste)


def test_leituras_so_fazem_get(ambiente):
    prod, _ = ambiente
    rodar(server.testar_conexao())
    rodar(server.listar_pagamentos(inicio="2026-01-01", fim="2026-01-31"))
    assert prod.chamadas and {c[0] for c in prod.chamadas} == {"GET"}


def test_listar_pagamentos_ambiente_teste_usa_credencial_de_teste(ambiente):
    prod, teste = ambiente
    rodar(server.listar_pagamentos(ambiente="teste"))
    assert teste.chamadas and not prod.chamadas


def test_erro_nao_vaza_token():
    def h(req):
        return httpx.Response(400, json={"message": f"token {TOKEN_PROD} invalido"})
    c = MercadoPago(TOKEN_PROD, transport=httpx.MockTransport(h))
    with pytest.raises(ErroMP) as e:
        rodar(c.get("/x"))
    assert TOKEN_PROD not in str(e.value)


def test_mascara_tokens_na_saida():
    s = str(mascarar({"access_token": "abc123456789", "texto": f"use {TOKEN_PROD} aqui"}))
    assert TOKEN_PROD not in s and "abc123456789" not in s


def test_datas():
    assert _data("2026-01-05") < _data("2026-01-05", True)
    with pytest.raises(ErroMP):
        _data("05/01/2026")


def test_app_exige_segredo_e_token(monkeypatch):
    monkeypatch.setattr(server, "MCP_SECRET", "curto")
    with pytest.raises(SystemExit):
        server.criar_app()
    monkeypatch.setattr(server, "MCP_SECRET", "s" * 30)
    monkeypatch.setattr(server, "TOKEN", "")
    with pytest.raises(SystemExit):
        server.criar_app()


def test_caminhos_sem_segredo_dao_404(monkeypatch):
    monkeypatch.setattr(server, "MCP_SECRET", "s" * 30)
    monkeypatch.setattr(server, "TOKEN", TOKEN_PROD)
    app = server.criar_app()

    async def chamar(caminho, cabecalhos=()):
        resp = {}

        async def send(m):
            if m["type"] == "http.response.start":
                resp["status"] = m["status"]

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        await app({"type": "http", "path": caminho, "headers": list(cabecalhos), "method": "GET"}, receive, send)
        return resp.get("status")

    assert rodar(chamar("/health")) == 200
    assert rodar(chamar("/qualquer")) == 404
    assert rodar(chamar("/errado/mcp")) == 404
    assert rodar(chamar("/mcp", [(b"authorization", b"Bearer errado")])) == 404
