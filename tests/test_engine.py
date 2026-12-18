from gardefou.engine import Engine, Masker
from gardefou.policy import parse_policy

TEXT = "Mon IBAN est FR76 3000 6000 0112 3456 7890 189 et ma carte 4111 1111 1111 1111."


def pol(**kw):
    base = {"mode": "enforce"}
    base.update(kw)
    return parse_policy(base)


def test_mask_and_restore():
    m = Masker()
    d, out = Engine().analyze(TEXT, pol(), "request", m)
    assert d.action == "mask"
    assert "FR76" not in out and "[IBAN_1]" in out and "[CARTE_BANCAIRE_1]" in out
    assert m.restore("Votre IBAN [IBAN_1] est noté") == "Votre IBAN FR76 3000 6000 0112 3456 7890 189 est noté"


def test_same_value_same_token():
    m = Masker()
    _, out = Engine().analyze("FR76 3000 6000 0112 3456 7890 189 / FR76 3000 6000 0112 3456 7890 189", pol(), "request", m)
    assert out.count("[IBAN_1]") == 2


def test_secret_blocks():
    d, _ = Engine().analyze("ma cle AKIAIOSFODNN7EXAMPLE", pol(), "request")
    assert d.action == "block" and "secret:AWS_ACCESS_KEY" in d.reasons


def test_observe_mode_never_changes_traffic():
    d, out = Engine().analyze(TEXT + " AKIAIOSFODNN7EXAMPLE", pol(mode="observe"), "request")
    assert d.action == "alert" and d.intended == "block" and out == TEXT + " AKIAIOSFODNN7EXAMPLE"


def test_entity_override():
    p = pol(request={"entities": {"IBAN": "allow", "CARTE_BANCAIRE": "allow"}})
    d, out = Engine().analyze(TEXT, p, "request")
    assert d.action == "allow" and out == TEXT


def test_unmaskable_falls_back_to_block():
    import base64
    t = "voir " + base64.b64encode("mon IBAN FR76 3000 6000 0112 3456 7890 189".encode()).decode()
    d, _ = Engine().analyze(t, pol(), "request")
    assert d.intended == "block"


def test_oversize():
    d, _ = Engine().analyze("a" * 50, pol(max_chars=10), "request")
    assert d.action == "block" and d.reasons == ["limit:max_chars"]


class Boom:
    def predict(self, text):
        raise RuntimeError("modèle cassé")


def test_model_failure_degrades_to_rules():
    d, _ = Engine(Boom()).analyze(TEXT, pol(), "request")
    assert d.action == "mask" and any(r.startswith("model_error") for r in d.reasons)


class FakeClf:
    def __init__(self, p):
        self.p = p

    def predict(self, text):
        from gardefou.model import Prediction
        return Prediction(self.p, 1.0)


class FakeJudge:
    calls = 0

    def classify(self, text):
        FakeJudge.calls += 1
        return {"normal": 0.1, "injection": 0.9, "sensitive_context": 0.0}, 5.0


def test_gray_zone_goes_to_judge_only_when_unsure():
    p = pol(judge={"enabled": True, "gray_zone_low": 0.35})
    e = Engine(FakeClf({"normal": 0.4, "injection": 0.6, "sensitive_context": 0.0}), FakeJudge())
    d, _ = e.analyze("texte ambigu", p, "request")
    assert d.action == "block" and "injection:JUDGE_INJECTION" in d.reasons
    n = FakeJudge.calls
    e2 = Engine(FakeClf({"normal": 0.95, "injection": 0.05, "sensitive_context": 0.0}), FakeJudge())
    e2.analyze("texte banal", p, "request")
    assert FakeJudge.calls == n  # pas d'appel au juge hors zone grise


def test_stream_restorer_handles_split_tokens():
    from gardefou.proxy import StreamRestorer
    m = Masker()
    tok = m.token("IBAN", "FR76 3000 6000 0112 3456 7890 189")
    rs = StreamRestorer(m)
    parts = ["Votre IBAN ", tok[:4], tok[4:9], tok[9:] + " est enregistré [voir", " annexe]"]
    out = "".join(rs.feed(p) for p in parts) + rs.flush()
    assert out == "Votre IBAN FR76 3000 6000 0112 3456 7890 189 est enregistré [voir annexe]"
