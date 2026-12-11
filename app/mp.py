"""Cliente enxuto (só leitura) da API do Mercado Pago."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

BASE = "https://api.mercadopago.com"
FUSO = timezone(timedelta(hours=-3))  # Brasília (sem horário de verão desde 2019)

STATUS_PAGAMENTO = {
    "approved": "aprovado", "pending": "pendente", "authorized": "autorizado", "in_process": "em análise",
    "in_mediation": "em disputa", "rejected": "recusado", "cancelled": "cancelado",
    "refunded": "reembolsado", "charged_back": "estornado (chargeback)",
}
STATUS_ASSINATURA = {
    "authorized": "ativa", "paused": "pausada", "cancelled": "cancelada", "pending": "pendente",
}


class ErroMP(Exception):
    """Erro já em texto seguro para mostrar ao usuário."""


def _data(v: str, fim: bool = False) -> str:
    """AAAA-MM-DD -> timestamp ISO no fuso de Brasília (início ou fim do dia)."""
    v = (v or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        raise ErroMP(f"Data inválida: '{v}'. Use AAAA-MM-DD.")
    try:
        d = datetime.strptime(v, "%Y-%m-%d")
    except ValueError:
        raise ErroMP(f"Data inválida: '{v}'.") from None
    d = d.replace(hour=23, minute=59, second=59, microsecond=999000, tzinfo=FUSO) if fim \
        else d.replace(tzinfo=FUSO)
    return d.isoformat(timespec="milliseconds")


class MercadoPago:
    def __init__(self, token: str, base: str = BASE, transport: httpx.AsyncBaseTransport | None = None):
        self._token = token
        self._http = httpx.AsyncClient(base_url=base, timeout=30, transport=transport,
                                       headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})

    def _limpo(self, texto: str) -> str:
        return str(texto).replace(self._token, "••••") if self._token else str(texto)

    async def post(self, caminho: str, corpo: dict, idempotencia: str = "") -> Any:
        cab = {"X-Idempotency-Key": idempotencia} if idempotencia else {}
        try:
            r = await self._http.post(caminho, json=corpo, headers=cab)
        except httpx.HTTPError as e:
            raise ErroMP(f"Não consegui falar com o Mercado Pago ({type(e).__name__}).") from None
        if r.status_code in (401, 403):
            raise ErroMP("O Mercado Pago recusou o token (401/403). Confira o token e as permissões.")
        if r.status_code >= 400:
            try:
                j = r.json() or {}
                msg = self._limpo(j.get("message") or j.get("error") or "")
            except ValueError:
                msg = ""
            raise ErroMP(f"O Mercado Pago respondeu {r.status_code}. {msg}".strip())
        try:
            return r.json()
        except ValueError:
            raise ErroMP("Resposta inesperada do Mercado Pago.") from None

    async def get(self, caminho: str, **params: Any) -> Any:
        q = {k: v for k, v in params.items() if v not in (None, "")}
        r = None
        for tentativa in range(2):
            try:
                r = await self._http.get(caminho, params=q)
            except httpx.HTTPError as e:
                raise ErroMP(f"Não consegui falar com o Mercado Pago ({type(e).__name__}).") from None
            if r.status_code == 429 and tentativa == 0:
                await asyncio.sleep(3)
                continue
            break
        assert r is not None
        if r.status_code in (401, 403):
            raise ErroMP("O Mercado Pago recusou o token (401/403). Confira o Access Token de produção e as permissões da aplicação.")
        if r.status_code == 404:
            raise ErroMP("Não encontrei isso no Mercado Pago (404).")
        if r.status_code == 429:
            raise ErroMP("Limite de chamadas do Mercado Pago atingido. Espere um pouco.")
        if r.status_code >= 400:
            try:
                msg = self._limpo((r.json() or {}).get("message") or "")
            except ValueError:
                msg = ""
            raise ErroMP(f"O Mercado Pago respondeu {r.status_code}. {msg}".strip())
        try:
            return r.json()
        except ValueError:
            raise ErroMP("Resposta inesperada do Mercado Pago.") from None

    # ----------------------------------------------------------- atalhos
    async def eu(self) -> dict:
        return await self.get("/users/me")

    async def saldo(self, user_id: str) -> dict:
        return await self.get(f"/users/{user_id}/mercadopago_account/balance")

    async def pagamento(self, pid: str) -> dict:
        return await self.get(f"/v1/payments/{pid}")

    async def pagamentos(self, inicio: str = "", fim: str = "", limite: int = 30, **filtros: Any) -> tuple[list[dict], int]:
        """Busca pagamentos (mais recentes primeiro). Devolve (itens, total_no_periodo)."""
        itens: list[dict] = []
        total = 0
        offset = 0
        if not inicio or not fim:  # a API exige o período: sem datas, usa os últimos 30 dias (Brasília)
            hoje = datetime.now(timezone(timedelta(hours=-3)))
            inicio = inicio or (hoje - timedelta(days=30)).strftime("%Y-%m-%d")
            fim = fim or hoje.strftime("%Y-%m-%d")
        while len(itens) < limite:
            lote = min(100, limite - len(itens))
            d = await self.get("/v1/payments/search", sort="date_created", criteria="desc",
                               range="date_created", begin_date=_data(inicio) if inicio else "",
                               end_date=_data(fim, True) if fim else "", limit=lote, offset=offset, **filtros)
            res = d.get("results") or []
            total = int((d.get("paging") or {}).get("total") or len(res))
            itens += res
            if len(res) < lote or len(itens) >= total:
                break
            offset += lote
        return itens[:limite], total

    async def assinaturas(self, limite: int = 30, **filtros: Any) -> tuple[list[dict], int]:
        d = await self.get("/preapproval/search", limit=min(limite, 100), offset=0, **filtros)
        res = d.get("results") or []
        return res[:limite], int((d.get("paging") or {}).get("total") or len(res))

    async def assinatura(self, aid: str) -> dict:
        return await self.get(f"/preapproval/{aid}")

    async def cobrancas_da_assinatura(self, aid: str, limite: int = 12) -> list[dict]:
        d = await self.get("/authorized_payments/search", preapproval_id=aid, limit=limite)
        return (d.get("results") or [])[:limite]

    async def reembolsos(self, pid: str) -> list[dict]:
        d = await self.get(f"/v1/payments/{pid}/refunds")
        return d if isinstance(d, list) else []

    async def pedidos(self, limite: int = 30, **filtros: Any) -> list[dict]:
        d = await self.get("/merchant_orders/search", limit=min(limite, 100), **filtros)
        return (d.get("elements") or [])[:limite]

    async def meios_de_pagamento(self) -> list[dict]:
        d = await self.get("/v1/payment_methods")
        return d if isinstance(d, list) else []

    async def clientes(self, email: str) -> list[dict]:
        d = await self.get("/v1/customers/search", email=email)
        return d.get("results") or []

    async def contestacao(self, cid: str) -> dict:
        return await self.get(f"/v1/chargebacks/{cid}")

    async def novo_usuario_de_teste(self, descricao: str, saldo: float) -> dict:
        corpo: dict[str, Any] = {"site_id": "MLB", "description": descricao}
        if saldo > 0:
            corpo["site_status"] = "active"
        return await self.post("/users/test_user", corpo)

    async def novo_pix(self, corpo: dict, chave: str) -> dict:
        return await self.post("/v1/payments", corpo, chave)
