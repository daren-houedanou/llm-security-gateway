"""Politiques par application (un fichier YAML par application)."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ACTIONS = ("allow", "alert", "mask", "block")
RANK = {a: i for i, a in enumerate(ACTIONS)}
CATEGORIES = ("pii", "secret", "injection", "sensitive_context")

DEFAULT_REQUEST = {"pii": "mask", "secret": "block", "injection": "block", "sensitive_context": "alert"}
DEFAULT_RESPONSE = {"pii": "mask", "secret": "mask", "injection": "alert", "sensitive_context": "alert"}


@dataclass
class DirectionPolicy:
    actions: dict[str, str]
    entities: dict[str, str] = field(default_factory=dict)
    scan_roles: tuple[str, ...] = ("user", "tool", "function")

    def action_for(self, category: str, entity: str) -> str:
        return self.entities.get(entity, self.actions.get(category, "allow"))


@dataclass
class Policy:
    app: str
    mode: str = "observe"          # observe | enforce
    upstream_base_url: str = "https://api.openai.com/v1"
    upstream_timeout: float = 120.0
    upstream_api_key_env: str | None = None
    request: DirectionPolicy = field(default_factory=lambda: DirectionPolicy(dict(DEFAULT_REQUEST)))
    response: DirectionPolicy = field(default_factory=lambda: DirectionPolicy(dict(DEFAULT_RESPONSE), scan_roles=("assistant",)))
    # Seuils de la couche 2. Vide = seuils calibrés fournis avec le modèle (gardefou.json).
    thresholds: dict[str, float] = field(default_factory=dict)
    unmaskable_fallback: str = "block"   # que faire d'un « mask » impossible (base64, détection du modèle)
    restore_placeholders: bool = True    # remet les vraies valeurs dans la réponse renvoyée au client
    use_model: bool = True
    use_judge: bool = False               # couche 3 (LLM juge) sur la zone grise
    judge_gray_zone_low: float = 0.35     # zone grise = [low, seuil[
    max_chars: int = 200_000              # au-delà : action oversize_action (coût, latence, déni de portefeuille)
    oversize_action: str = "block"
    block_message: str = ("Requête bloquée par la politique de sécurité ({reason}). "
                          "Référence : {request_id}.")

    @property
    def observe(self) -> bool:
        return self.mode != "enforce"

    @property
    def upstream_api_key(self) -> str | None:
        return os.environ.get(self.upstream_api_key_env) if self.upstream_api_key_env else None


def _direction(raw: dict | None, defaults: dict, roles: tuple[str, ...]) -> DirectionPolicy:
    raw = raw or {}
    actions = dict(defaults)
    actions.update(raw.get("actions", {}))
    for k, a in actions.items():
        if k not in CATEGORIES:
            raise ValueError(f"Catégorie inconnue : {k}")
        if a not in ACTIONS:
            raise ValueError(f"Action inconnue pour {k} : {a} (attendu : {ACTIONS})")
    entities = {str(k).upper(): v for k, v in (raw.get("entities") or {}).items()}
    for k, a in entities.items():
        if a not in ACTIONS:
            raise ValueError(f"Action inconnue pour l'entité {k} : {a}")
    return DirectionPolicy(actions, entities, tuple(raw.get("scan_roles", roles)))


def parse_policy(data: dict, name: str = "default") -> Policy:
    up = data.get("upstream") or {}
    mode = data.get("mode", "observe")
    if mode not in ("observe", "enforce"):
        raise ValueError(f"mode doit valoir observe ou enforce, pas {mode}")
    p = Policy(
        app=data.get("app", name),
        mode=mode,
        upstream_base_url=os.path.expandvars(up.get("base_url", "https://api.openai.com/v1")).rstrip("/"),
        upstream_timeout=float(up.get("timeout", 120)),
        upstream_api_key_env=up.get("api_key_env"),
        request=_direction(data.get("request"), DEFAULT_REQUEST, ("user", "tool", "function")),
        response=_direction(data.get("response"), DEFAULT_RESPONSE, ("assistant",)),
        unmaskable_fallback=data.get("unmaskable_fallback", "block"),
        restore_placeholders=bool(data.get("restore_placeholders", True)),
        use_model=bool(data.get("use_model", True)),
        use_judge=bool((data.get("judge") or {}).get("enabled", False)),
        judge_gray_zone_low=float((data.get("judge") or {}).get("gray_zone_low", 0.35)),
        max_chars=int(data.get("max_chars", 200_000)),
        oversize_action=data.get("oversize_action", "block"),
    )
    p.thresholds.update({k: float(v) for k, v in (data.get("thresholds") or {}).items()})
    if "block_message" in data:
        p.block_message = data["block_message"]
    if p.unmaskable_fallback not in ACTIONS:
        raise ValueError("unmaskable_fallback invalide")
    return p


class PolicyStore:
    """Charge ``<dossier>/*.yaml`` ; recharge à chaud quand un fichier change."""

    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self._lock = threading.Lock()
        self._mtimes: dict[Path, float] = {}
        self._policies: dict[str, Policy] = {}
        self._last_check = 0.0
        self.check_interval = 2.0
        self.reload()

    def _scan(self) -> dict[Path, float]:
        if not self.dir.exists():
            return {}
        return {f: f.stat().st_mtime for f in sorted(self.dir.glob("*.y*ml"))}

    def reload(self) -> None:
        mtimes = self._scan()
        policies: dict[str, Policy] = {}
        for f in mtimes:
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            pol = parse_policy(data, f.stem)
            policies[pol.app] = pol
        if "default" not in policies:
            policies["default"] = Policy(app="default")
        with self._lock:
            self._policies, self._mtimes = policies, mtimes

    def get(self, app: str | None) -> Policy:
        now = time.monotonic()
        if now - self._last_check > self.check_interval:
            self._last_check = now
            if self._scan() != self._mtimes:
                self.reload()
        with self._lock:
            return self._policies.get(app or "default") or self._policies["default"]

    @property
    def apps(self) -> list[str]:
        return sorted(self._policies)
