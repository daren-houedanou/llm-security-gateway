from gardefou.model import BaseClassifier, CascadeClassifier, Prediction


class Fixed(BaseClassifier):
    def __init__(self, probs, thr):
        self.p, self.suggested_thresholds, self.n = probs, thr, 0

    def predict(self, text):
        self.n += 1
        return Prediction(dict(self.p), 0.0)


def mk(p1, p2, low=0.5):
    a = Fixed(p1, {"injection": 0.5, "sensitive_context": 0.5})
    b = Fixed(p2, {"injection": 0.96, "sensitive_context": 0.93})
    return CascadeClassifier(a, b, low), a, b


def label(pred):
    return pred.label


def test_rescale_threshold_maps_to_half():
    assert abs(CascadeClassifier._rescale(0.96, 0.96) - 0.5) < 1e-9
    assert CascadeClassifier._rescale(0.95, 0.96) < 0.5 < CascadeClassifier._rescale(0.97, 0.96)


def test_primary_detection_skips_encoder():
    c, a, b = mk({"normal": 0.1, "injection": 0.9, "sensitive_context": 0.0},
                 {"normal": 1.0, "injection": 0.0, "sensitive_context": 0.0})
    assert label(c.predict("x")) == "injection" and b.n == 0


def test_clear_normal_skips_encoder():
    c, a, b = mk({"normal": 0.95, "injection": 0.05, "sensitive_context": 0.05},
                 {"normal": 0.0, "injection": 0.0, "sensitive_context": 1.0})
    assert label(c.predict("x")) == "normal" and b.n == 0


def test_gray_zone_calls_encoder_and_unions():
    c, a, b = mk({"normal": 0.6, "injection": 0.05, "sensitive_context": 0.35},
                 {"normal": 0.02, "injection": 0.01, "sensitive_context": 0.97})
    p = c.predict("x")
    assert b.n == 1 and label(p) == "sensitive_context"
    assert p.probs["sensitive_context"] >= 0.5 > p.probs["injection"]


def test_gray_zone_encoder_below_its_threshold_stays_normal():
    c, a, b = mk({"normal": 0.6, "injection": 0.05, "sensitive_context": 0.35},
                 {"normal": 0.1, "injection": 0.0, "sensitive_context": 0.9})  # 0.9 < 0.93
    assert label(c.predict("x")) == "normal"
