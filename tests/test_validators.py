import pytest
from faker import Faker

from gardefou.detectors import validators as v


@pytest.fixture(scope="module")
def fake():
    f = Faker("fr_FR")
    f.seed_instance(42)
    return f


def nir_with_key(body13: str) -> str:
    n = body13.replace("2A", "19").replace("2B", "18")
    return body13 + f"{97 - int(n) % 97:02d}"


def test_nir_valid_and_formatted(fake):
    for _ in range(200):
        assert v.nir_ok(fake.ssn())
    assert v.nir_ok("1 84 12 75 115 423 " + nir_with_key("1841275115423")[-2:])


def test_nir_corse():
    assert v.nir_ok(nir_with_key("28405" + "2A" + "123456"))
    assert v.nir_ok(nir_with_key("18405" + "2B" + "123456"))


def test_nir_rejects_bad_key_and_month():
    good = nir_with_key("1841275115423")
    bad = good[:-2] + f"{(int(good[-2:]) + 1) % 97:02d}"
    assert not v.nir_ok(bad)
    assert not v.nir_ok(nir_with_key("1841575115423"))  # mois 15
    assert not v.nir_ok("123")


def test_iban(fake):
    for _ in range(200):
        assert v.iban_ok(fake.iban())
    assert v.iban_ok("FR76 3000 6000 0112 3456 7890 189")
    assert v.iban_ok("DE89 3704 0044 0532 0130 00")
    assert not v.iban_ok("FR76 3000 6000 0112 3456 7890 188")
    assert not v.iban_ok("FR76 3000 6000 0112 3456 7890")  # mauvaise longueur


def test_siret_siren(fake):
    for _ in range(100):
        assert v.siret_ok(fake.siret())
        assert v.siren_ok(fake.siren())
    assert v.siret_ok("35600000000001")  # La Poste : somme des chiffres multiple de 5
    assert v.siret_ok("35600000000048")  # siège, Luhn classique
    assert not v.siret_ok("35600000000002")
    assert not v.siret_ok("12345678901234")


def test_cards():
    assert v.card_ok("4111 1111 1111 1111")
    assert v.card_ok("5555-5555-5555-4444")
    assert v.card_ok("378282246310005")  # Amex
    assert not v.card_ok("4111 1111 1111 1112")
    assert not v.card_ok("0000000000000000")
    assert not v.card_ok("9111111111111111")  # préfixe inconnu


def test_tva():
    assert v.fr_vat_ok("FR40303265045")
    assert not v.fr_vat_ok("FR41303265045")
