"""Proxy compatible API OpenAI.

L'application cliente change seulement l'URL de base :
    https://api.openai.com/v1  ->  http://gardefou:8080/a/<application>/v1
(ou garde ``/v1`` et envoie l'en-tête ``X-GardeFou-App``).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

from .audit import AuditLogger, Stats, build_event, load_stats_from_file
from .engine import Decision, Engine, Masker
from .model import load_classifier
from .policy import RANK, Policy, PolicyStore

log = logging.getLogger("gardefou")
STATIC = Path(__file__).parent / "static"
HOP_HEADERS = {"host", "content-length", "connection", "keep-alive", "transfer-encoding",
               "accept-encoding", "x-gardefou-app", "x-gardefou-user", "te", "upgrade"}


class State:
    policies: PolicyStore
    engine: Engine
    audit: AuditLogger
    stats: Stats
    http: httpx.AsyncClient


S = State()


@asynccontextmanager
async def lifespan(app: FastAPI):
    S.policies = PolicyStore(os.environ.get("GARDEFOU_POLICY_DIR", "config/policies"))
    clf = load_classifier(os.environ.get("GARDEFOU_MODEL_DIR", "models/baseline"))
    if clf is None:
        log.warning("Aucun modèle chargé : seule la couche 1 (règles) est active.")
    judge = None
    if os.environ.get("GARDEFOU_JUDGE_MODEL"):
        from .judge import LLMJudge
        judge = LLMJudge()
        log.info("Couche 3 (LLM juge) disponible pour la zone grise : %s", judge.model)
    S.engine = Engine(clf, judge)
    S.stats = Stats()
    audit_file = os.environ.get("GARDEFOU_AUDIT_FILE", "logs/gardefou-audit.jsonl")
    n = load_stats_from_file(audit_file, S.stats)
    if n:
        log.info("%d événements rechargés pour le tableau de bord", n)
    S.audit = AuditLogger.from_env(stats=S.stats)
    S.http = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10))
    yield
    S.audit.flush()
    await S.http.aclose()


app = FastAPI(title="GardeFou", description="Pare-feu LLM francophone", lifespan=lifespan)


# --------------------------------------------------------------------------- outils

def _text_parts(content: Any) -> list[tuple[Any, str]]:
    """Renvoie [(clé, texte)] pour un contenu de message (chaîne ou liste de parties)."""
    if isinstance(content, str):
        return [(None, content)]
    if isinstance(content, list):
        return [(i, p.get("text", "")) for i, p in enumerate(content)
                if isinstance(p, dict) and p.get("type") in ("text", "input_text", "output_text")]
    return []


def _set_part(msg: dict, key: Any, text: str) -> None:
    if key is None:
        msg["content"] = text
    else:
        msg["content"][key]["text"] = text


def _app_name(request: Request, app_from_path: str | None) -> str:
    return app_from_path or request.headers.get("x-gardefou-app") or "default"


def _client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else None


def _record(request: Request, rid: str, pol: Policy, direction: str, d: Decision,
            body: dict, chars: int, t0: float) -> None:
    S.audit.emit(build_event(
        request_id=rid, app=pol.app, direction=direction, decision=d, mode=pol.mode,
        user=request.headers.get("x-gardefou-user") or body.get("user"),
        client_ip=_client_ip(request), model=body.get("model"), text_chars=chars,
        total_latency_ms=(time.perf_counter() - t0) * 1000,
    ))


def _blocked(pol: Policy, d: Decision, rid: str, direction: str) -> JSONResponse:
    reason = ", ".join(sorted({r.split(":")[0] for r in d.reasons})) or "politique"
    return JSONResponse(status_code=403, headers={"x-gardefou-request-id": rid}, content={"error": {
        "message": pol.block_message.format(reason=reason, request_id=rid),
        "type": "gardefou_blocked", "code": f"{direction}_blocked", "param": None,
    }})


def _upstream_error(rid: str, exc: Exception) -> JSONResponse:
    log.error("LLM amont injoignable (%s) : %s", rid, exc)
    return JSONResponse(status_code=502, headers={"x-gardefou-request-id": rid}, content={"error": {
        "message": f"Le fournisseur LLM est injoignable. Référence : {rid}.",
        "type": "gardefou_upstream_error", "code": "upstream_unreachable", "param": None}})


def _upstream_headers(request: Request, pol: Policy) -> dict[str, str]:
    h = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
    if pol.upstream_api_key:
        h["authorization"] = f"Bearer {pol.upstream_api_key}"
    return h


def _response_needs_buffering(pol: Policy) -> bool:
    if pol.observe:
        return False
    return any(RANK[a] >= RANK["mask"] for a in list(pol.response.actions.values()) + list(pol.response.entities.values()))


def analyze_messages(messages: list[dict], pol: Policy, masker: Masker) -> tuple[Decision, list[dict], int]:
    total = Decision()
    out = copy.deepcopy(messages)
    chars = 0
    for msg in out:
        if msg.get("role") not in pol.request.scan_roles:
            continue
        for key, text in _text_parts(msg.get("content")):
            chars += len(text)
            d, new_text = S.engine.analyze(text, pol, "request", masker)
            total.merge(d)
            if new_text != text:
                _set_part(msg, key, new_text)
    return total, out, chars


class StreamRestorer:
    """Remet les vraies valeurs à la place des jetons ``[NIR_1]`` dans un flux,
    même quand un jeton est coupé entre deux morceaux."""

    def __init__(self, masker: Masker):
        self.masker = masker
        self.pending = ""

    def feed(self, chunk: str) -> str:
        buf = self.pending + chunk
        cut = buf.rfind("[")
        if cut != -1 and "]" not in buf[cut:] and len(buf) - cut < 48:
            self.pending, buf = buf[cut:], buf[:cut]
        else:
            self.pending = ""
        return self.masker.restore(buf)

    def flush(self) -> str:
        out, self.pending = self.masker.restore(self.pending), ""
        return out


# --------------------------------------------------------------------------- routes OpenAI

@app.post("/v1/chat/completions")
@app.post("/a/{app_name}/v1/chat/completions")
async def chat_completions(request: Request, app_name: str | None = None):
    t0 = time.perf_counter()
    rid = f"gf-{uuid.uuid4().hex[:16]}"
    pol = S.policies.get(_app_name(request, app_name))
    body = await request.json()
    masker = Masker()

    d_req, messages, chars = await run_in_threadpool(analyze_messages, body.get("messages", []), pol, masker)
    _record(request, rid, pol, "request", d_req, body, chars, t0)
    if d_req.action == "block":
        return _blocked(pol, d_req, rid, "request")
    fwd = dict(body, messages=messages) if d_req.action == "mask" else body
    url = f"{pol.upstream_base_url}/chat/completions"
    headers = _upstream_headers(request, pol)

    if body.get("stream"):
        return await _stream_chat(request, rid, pol, body, fwd, url, headers, masker, t0)

    try:
        r = await S.http.post(url, json=fwd, headers=headers, timeout=pol.upstream_timeout)
    except httpx.HTTPError as exc:
        return _upstream_error(rid, exc)
    if r.status_code >= 400:
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
    d_resp, data = await run_in_threadpool(_filter_completion, r.json(), pol, masker)
    _record(request, rid, pol, "response", d_resp, body, 0, t0)
    if d_resp.action == "block":
        return _blocked(pol, d_resp, rid, "response")
    return JSONResponse(data, headers={"x-gardefou-request-id": rid, "x-gardefou-action": d_req.action})


def _filter_completion(data: dict, pol: Policy, masker: Masker) -> tuple[Decision, dict]:
    total = Decision()
    for ch in data.get("choices", []):
        msg = ch.get("message") or {}
        for key, text in _text_parts(msg.get("content")):
            d, new_text = S.engine.analyze(text, pol, "response")
            total.merge(d)
            if pol.restore_placeholders:
                new_text = masker.restore(new_text)
            if new_text != text:
                _set_part(msg, key, new_text)
        if "text" in ch and isinstance(ch["text"], str):  # /v1/completions
            d, new_text = S.engine.analyze(ch["text"], pol, "response")
            total.merge(d)
            ch["text"] = masker.restore(new_text) if pol.restore_placeholders else new_text
    return total, data


async def _stream_chat(request, rid, pol, body, fwd, url, headers, masker, t0):
    buffered = _response_needs_buffering(pol)

    async def gen() -> AsyncIterator[bytes]:
        texts: dict[int, list[str]] = {}
        restorers: dict[int, StreamRestorer] = {}
        last_chunk: dict | None = None
        held: list[dict] = []
        async with S.http.stream("POST", url, json=fwd, headers=headers, timeout=pol.upstream_timeout) as r:
            if r.status_code >= 400:
                err = await r.aread()
                yield b"data: " + err + b"\n\n"
                return
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                last_chunk = chunk
                for ch in chunk.get("choices", []):
                    delta = ch.get("delta") or {}
                    if isinstance(delta.get("content"), str):
                        idx = ch.get("index", 0)
                        texts.setdefault(idx, []).append(delta["content"])
                        if not buffered and pol.restore_placeholders:
                            rs = restorers.setdefault(idx, StreamRestorer(masker))
                            delta["content"] = rs.feed(delta["content"])
                if buffered:
                    held.append(chunk)
                else:
                    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode()

        if not buffered:
            for idx, rs in restorers.items():
                rest = rs.flush()
                if rest and last_chunk:
                    tail = {**last_chunk, "choices": [{"index": idx, "delta": {"content": rest}, "finish_reason": None}]}
                    yield f"data: {json.dumps(tail, ensure_ascii=False)}\n\n".encode()

        # Analyse de la réponse complète.
        total = Decision()
        final: dict[int, str] = {}
        for idx, parts in texts.items():
            d, new_text = S.engine.analyze("".join(parts), pol, "response")
            total.merge(d)
            final[idx] = masker.restore(new_text) if pol.restore_placeholders else new_text
        _record(request, rid, pol, "response", total, body, 0, t0)

        if buffered:
            if total.action == "block":
                reason = ", ".join(sorted({r.split(":")[0] for r in total.reasons}))
                final = {i: pol.block_message.format(reason=reason, request_id=rid) for i in final or {0: ""}}
            base = held[0] if held else {"id": rid, "object": "chat.completion.chunk", "model": body.get("model")}
            finish = {}
            for c in held:
                for ch in c.get("choices", []):
                    if ch.get("finish_reason"):
                        finish[ch.get("index", 0)] = ch["finish_reason"]
            for idx, text in final.items():
                out = {**base, "choices": [{"index": idx, "delta": {"role": "assistant", "content": text},
                                            "finish_reason": finish.get(idx, "stop")}]}
                yield f"data: {json.dumps(out, ensure_ascii=False)}\n\n".encode()
            # Les morceaux sans contenu (usage, appels d'outils) sont relayés tels quels.
            for c in held:
                if not any(isinstance((ch.get("delta") or {}).get("content"), str) for ch in c.get("choices", [])) \
                        and (c.get("usage") or any((ch.get("delta") or {}).get("tool_calls") for ch in c.get("choices", []))):
                    yield f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode()
        yield b"data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"x-gardefou-request-id": rid, "cache-control": "no-cache"})


@app.post("/v1/completions")
@app.post("/a/{app_name}/v1/completions")
async def completions(request: Request, app_name: str | None = None):
    t0 = time.perf_counter()
    rid = f"gf-{uuid.uuid4().hex[:16]}"
    pol = S.policies.get(_app_name(request, app_name))
    body = await request.json()
    masker = Masker()
    prompts = body.get("prompt", "")
    single = isinstance(prompts, str)
    plist = [prompts] if single else list(prompts)
    total, new = Decision(), []
    for p in plist:
        d, t = S.engine.analyze(p if isinstance(p, str) else "", pol, "request", masker)
        total.merge(d)
        new.append(t)
    _record(request, rid, pol, "request", total, body, sum(len(p) for p in plist if isinstance(p, str)), t0)
    if total.action == "block":
        return _blocked(pol, total, rid, "request")
    fwd = dict(body, prompt=new[0] if single else new) if total.action == "mask" else body
    fwd["stream"] = False  # simplification : flux non géré sur l'ancienne API
    try:
        r = await S.http.post(f"{pol.upstream_base_url}/completions", json=fwd,
                              headers=_upstream_headers(request, pol), timeout=pol.upstream_timeout)
    except httpx.HTTPError as exc:
        return _upstream_error(rid, exc)
    if r.status_code >= 400:
        return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
    d_resp, data = _filter_completion(r.json(), pol, masker)
    _record(request, rid, pol, "response", d_resp, body, 0, t0)
    if d_resp.action == "block":
        return _blocked(pol, d_resp, rid, "response")
    return JSONResponse(data, headers={"x-gardefou-request-id": rid})


@app.post("/v1/embeddings")
@app.post("/a/{app_name}/v1/embeddings")
async def embeddings(request: Request, app_name: str | None = None):
    """Les textes envoyés pour vectorisation finissent dans une base : on les filtre aussi."""
    t0 = time.perf_counter()
    rid = f"gf-{uuid.uuid4().hex[:16]}"
    pol = S.policies.get(_app_name(request, app_name))
    body = await request.json()
    inputs = body.get("input", "")
    single = isinstance(inputs, str)
    ilist = [inputs] if single else list(inputs)
    total, new = Decision(), []
    for x in ilist:
        if isinstance(x, str):
            d, t = S.engine.analyze(x, pol, "request", Masker())
            total.merge(d)
            new.append(t)
        else:
            new.append(x)  # jetons déjà encodés
    _record(request, rid, pol, "request", total, body, sum(len(x) for x in ilist if isinstance(x, str)), t0)
    if total.action == "block":
        return _blocked(pol, total, rid, "request")
    fwd = dict(body, input=new[0] if single else new) if total.action == "mask" else body
    try:
        r = await S.http.post(f"{pol.upstream_base_url}/embeddings", json=fwd,
                              headers=_upstream_headers(request, pol), timeout=pol.upstream_timeout)
    except httpx.HTTPError as exc:
        return _upstream_error(rid, exc)
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))


@app.get("/v1/models")
@app.get("/a/{app_name}/v1/models")
async def models(request: Request, app_name: str | None = None):
    pol = S.policies.get(_app_name(request, app_name))
    r = await S.http.get(f"{pol.upstream_base_url}/models", headers=_upstream_headers(request, pol))
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))


# --------------------------------------------------------------------------- API GardeFou

@app.post("/gardefou/analyze")
async def analyze(request: Request):
    """Analyse un texte sans appeler de LLM (intégration directe, tests, banc d'essai)."""
    body = await request.json()
    pol = S.policies.get(body.get("app"))
    d, out = S.engine.analyze(body.get("text", ""), pol, body.get("direction", "request"))
    return {
        "action": d.action, "intended_action": d.intended, "reasons": d.reasons,
        "findings": [f.to_log() for f in d.findings], "model_probs": d.model_probs,
        "latency_ms": d.latency_ms, "text": out if body.get("return_text") else None,
    }


@app.get("/gardefou/stats")
async def stats():
    return S.stats.snapshot()


@app.get("/gardefou/policies")
async def policies():
    return {a: {"mode": S.policies.get(a).mode, "upstream": S.policies.get(a).upstream_base_url}
            for a in S.policies.apps}


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "model": type(S.engine.classifier).__name__ if S.engine.classifier else None}


@app.get("/metrics", response_class=PlainTextResponse)
async def metrics():
    snap = S.stats.snapshot()
    lines = ["# TYPE gardefou_decisions_total counter"]
    for k, n in snap["totals"].items():
        direction, action = k.split(":")
        lines.append(f'gardefou_decisions_total{{direction="{direction}",action="{action}"}} {n}')
    lines.append("# TYPE gardefou_entities_total counter")
    for e, n in snap["entities"].items():
        lines.append(f'gardefou_entities_total{{entity="{e}"}} {n}')
    if snap["latency_ms"]["p50"] is not None:
        lines.append(f'gardefou_analysis_latency_ms{{quantile="0.5"}} {snap["latency_ms"]["p50"]}')
        lines.append(f'gardefou_analysis_latency_ms{{quantile="0.95"}} {snap["latency_ms"]["p95"]}')
    return "\n".join(lines) + "\n"


@app.get("/", response_class=HTMLResponse)
@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    return (STATIC / "dashboard.html").read_text(encoding="utf-8")


def main() -> None:
    import uvicorn

    logging.basicConfig(level=os.environ.get("GARDEFOU_LOG_LEVEL", "INFO"))
    uvicorn.run("gardefou.proxy:app", host=os.environ.get("GARDEFOU_HOST", "0.0.0.0"),
                port=int(os.environ.get("GARDEFOU_PORT", "8080")), workers=1)


if __name__ == "__main__":
    main()
