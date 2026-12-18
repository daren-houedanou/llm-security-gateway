import json

from gardefou.audit import build_event
from gardefou.engine import Engine
from gardefou.policy import parse_policy

SECRET_VALUES = ["FR76 3000 6000 0112 3456 7890 189", "FR7630006000011234567890189", "AKIAIOSFODNN7EXAMPLE"]


def test_audit_event_never_contains_sensitive_values():
    text = "IBAN FR76 3000 6000 0112 3456 7890 189, clé AKIAIOSFODNN7EXAMPLE, utilisateur jean@exemple.fr"
    d, _ = Engine().analyze(text, parse_policy({"mode": "enforce"}), "request")
    ev = build_event(request_id="gf-1", app="test", direction="request", decision=d, mode="enforce",
                     user="jean@exemple.fr", client_ip="10.0.0.1", model="gpt", text_chars=len(text),
                     total_latency_ms=1.0)
    raw = json.dumps(ev, ensure_ascii=False)
    for s in SECRET_VALUES + ["jean@exemple.fr"]:
        assert s not in raw
    assert ev["event"]["kind"] == "alert" and ev["gardefou"]["entities"]["IBAN"] == 1
    assert len(ev["user"]["hash"]) == 20
