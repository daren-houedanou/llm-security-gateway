"""Journalisation des décisions au format ECS (Elastic Common Schema).

Principe : on trace *ce qui a été décidé et pourquoi*, jamais la donnée
sensible. Ni le texte, ni les valeurs détectées ne sont écrits ; seuls le
type d'entité, la couche, le score et la position éventuelle de la vue.
L'identifiant utilisateur est pseudonymisé par HMAC.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import queue
import secrets
import sys
import threading
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path

from .engine import Decision

log = logging.getLogger("gardefou.audit")

_KEY = os.environ.get("GARDEFOU_HMAC_KEY")
if not _KEY:
    _KEY = secrets.token_hex(32)
    log.warning("GARDEFOU_HMAC_KEY absent : clé éphémère, les pseudonymes changeront au redémarrage.")


def pseudonymize(value: str | None) -> str | None:
    if not value:
        return None
    return hmac.new(_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()[:20]


SEVERITY = {"allow": 1, "alert": 3, "mask": 4, "block": 6}


def build_event(*, request_id: str, app: str, direction: str, decision: Decision, mode: str,
                user: str | None, client_ip: str | None, model: str | None,
                text_chars: int, total_latency_ms: float) -> dict:
    cats = sorted({f.category for f in decision.findings})
    entities = Counter(f.entity for f in decision.findings)
    flagged = decision.intended != "allow"
    return {
        "@timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "ecs": {"version": "8.11.0"},
        "event": {
            "kind": "alert" if flagged else "event",
            "category": ["intrusion_detection"] if flagged else ["web"],
            "type": ["denied"] if decision.action == "block" else (["info"] if not flagged else ["indicator"]),
            "action": decision.action,
            "outcome": "failure" if decision.action == "block" else "success",
            "severity": SEVERITY[decision.intended],
            "dataset": "gardefou.audit",
            "module": "gardefou",
            "id": request_id,
            "duration": int(total_latency_ms * 1e6),  # nanosecondes (ECS)
        },
        "observer": {"type": "llm-firewall", "product": "GardeFou", "vendor": "GardeFou"},
        "user": {"hash": pseudonymize(user)} if user else {},
        "source": {"ip": client_ip} if client_ip else {},
        "rule": {"name": decision.reasons[:20]} if decision.reasons else {},
        "labels": {"app": app, "direction": direction, "mode": mode},
        "gardefou": {
            "app": app,
            "direction": direction,
            "mode": mode,
            "action": decision.action,
            "intended_action": decision.intended,
            "categories": cats,
            "entities": dict(entities),
            "findings": [f.to_log() for f in decision.findings[:50]],
            "model_probs": {k: round(v, 4) for k, v in (decision.model_probs or {}).items()},
            "latency_ms": {k: round(v, 3) for k, v in decision.latency_ms.items()},
            "llm_model": model,
            "text_chars": text_chars,
        },
    }


class Stats:
    """Agrégats en mémoire pour le tableau de bord et /metrics."""

    def __init__(self, recent: int = 200):
        self.lock = threading.Lock()
        self.total = Counter()           # (direction, action)
        self.by_app = Counter()          # (app, action)
        self.by_entity = Counter()       # entity (bloqué / masqué / alerté)
        self.by_category = Counter()
        self.timeline: Counter = Counter()  # minute -> nb d'événements à risque
        self.latencies: deque[float] = deque(maxlen=5000)
        self.recent: deque[dict] = deque(maxlen=recent)

    def add(self, ev: dict) -> None:
        g = ev["gardefou"]
        with self.lock:
            self.total[(g["direction"], g["action"])] += 1
            self.by_app[(g["app"], g["intended_action"])] += 1
            if g["intended_action"] != "allow":
                for e, n in g["entities"].items():
                    self.by_entity[e] += n
                for c in g["categories"]:
                    self.by_category[c] += 1
                self.timeline[ev["@timestamp"][:16]] += 1
                self.recent.appendleft({
                    "ts": ev["@timestamp"], "app": g["app"], "direction": g["direction"],
                    "action": g["action"], "intended": g["intended_action"],
                    "reasons": ev.get("rule", {}).get("name", []),
                })
            self.latencies.append(sum(g["latency_ms"].values()))

    def snapshot(self) -> dict:
        with self.lock:
            lat = sorted(self.latencies)
            pct = lambda q: round(lat[min(len(lat) - 1, int(q * len(lat)))], 2) if lat else None
            apps: dict[str, dict] = {}
            for (app, act), n in self.by_app.items():
                apps.setdefault(app, {"total": 0, "risky": 0, "by_action": {}})
                apps[app]["total"] += n
                apps[app]["by_action"][act] = apps[app]["by_action"].get(act, 0) + n
                if act != "allow":
                    apps[app]["risky"] += n
            for a in apps.values():
                a["risk_rate"] = round(a["risky"] / a["total"], 4) if a["total"] else 0.0
            return {
                "totals": {f"{d}:{a}": n for (d, a), n in self.total.items()},
                "apps": dict(sorted(apps.items(), key=lambda kv: -kv[1]["risk_rate"])),
                "entities": dict(self.by_entity.most_common(20)),
                "categories": dict(self.by_category),
                "timeline": dict(sorted(self.timeline.items())[-180:]),
                "latency_ms": {"p50": pct(0.5), "p95": pct(0.95), "n": len(lat)},
                "recent": list(self.recent)[:50],
            }


class AuditLogger:
    """Écrit les événements vers un fichier JSONL, la sortie standard et/ou Elasticsearch.

    L'écriture se fait dans un fil séparé pour ne pas ajouter de latence au proxy.
    """

    def __init__(self, path: str | None = None, stdout: bool = False,
                 es_url: str | None = None, es_index: str = "logs-gardefou.audit-default",
                 es_api_key: str | None = None, stats: Stats | None = None):
        self.path = Path(path) if path else None
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stdout = stdout
        self.es_url, self.es_index, self.es_api_key = es_url, es_index, es_api_key
        self.stats = stats or Stats()
        self.q: queue.Queue[dict | None] = queue.Queue(maxsize=50_000)
        self.thread = threading.Thread(target=self._run, daemon=True, name="gardefou-audit")
        self.thread.start()

    @classmethod
    def from_env(cls, stats: Stats | None = None) -> "AuditLogger":
        return cls(
            path=os.environ.get("GARDEFOU_AUDIT_FILE", "logs/gardefou-audit.jsonl"),
            stdout=os.environ.get("GARDEFOU_AUDIT_STDOUT", "0") == "1",
            es_url=os.environ.get("GARDEFOU_ES_URL"),
            es_index=os.environ.get("GARDEFOU_ES_INDEX", "logs-gardefou.audit-default"),
            es_api_key=os.environ.get("GARDEFOU_ES_API_KEY"),
            stats=stats,
        )

    def emit(self, ev: dict) -> None:
        self.stats.add(ev)
        try:
            self.q.put_nowait(ev)
        except queue.Full:
            log.error("File d'audit pleine : événement %s perdu", ev["event"]["id"])

    def _run(self) -> None:
        fh = self.path.open("a", encoding="utf-8") if self.path else None
        client = None
        if self.es_url:
            import httpx
            headers = {"Content-Type": "application/x-ndjson"}
            if self.es_api_key:
                headers["Authorization"] = f"ApiKey {self.es_api_key}"
            client = httpx.Client(base_url=self.es_url, headers=headers, timeout=10)
        batch: list[dict] = []
        last_flush = time.monotonic()
        while True:
            try:
                ev = self.q.get(timeout=1.0)
            except queue.Empty:
                ev = None
            if ev is not None:
                line = json.dumps(ev, ensure_ascii=False)
                if fh:
                    fh.write(line + "\n")
                    fh.flush()
                if self.stdout:
                    sys.stdout.write(line + "\n")
                if client:
                    batch.append(ev)
            if client and batch and (len(batch) >= 200 or time.monotonic() - last_flush > 2):
                body = "".join('{"create":{}}\n' + json.dumps(e, ensure_ascii=False) + "\n" for e in batch)
                try:
                    r = client.post(f"/{self.es_index}/_bulk", content=body.encode())
                    if r.status_code >= 300 or r.json().get("errors"):
                        log.error("Envoi Elasticsearch partiellement en échec : %s", r.text[:300])
                except Exception as exc:  # noqa: BLE001 — la journalisation ne doit jamais tuer le proxy
                    log.error("Elasticsearch injoignable : %s", exc)
                batch, last_flush = [], time.monotonic()

    def flush(self, timeout: float = 2.0) -> None:
        end = time.monotonic() + timeout
        while not self.q.empty() and time.monotonic() < end:
            time.sleep(0.01)


def load_stats_from_file(path: str | Path, stats: Stats, max_lines: int = 200_000) -> int:
    """Recharge les agrégats depuis le journal JSONL (au démarrage du proxy)."""
    p = Path(path)
    if not p.exists():
        return 0
    n = 0
    with p.open(encoding="utf-8") as fh:
        for line in deque(fh, maxlen=max_lines):
            try:
                stats.add(json.loads(line))
                n += 1
            except (json.JSONDecodeError, KeyError):
                continue
    return n
