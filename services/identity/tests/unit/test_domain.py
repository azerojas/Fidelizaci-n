import base64
from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from cryptography.exceptions import InvalidTag
from hypothesis import given
from hypothesis import strategies as st
from identity.domain.errors import InvalidPhone, WeakPassword, WeakPin
from identity.domain.policies.contact import mask_phone, normalize_phone
from identity.domain.policies.credentials import check_password, check_pin, lock_after
from identity.domain.policies.roles import can_manage
from identity.domain.policies.totp import code_for, matching_step
from service_kit.crypto import BlindIndex, FieldCipher

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()


@pytest.mark.parametrize("raw", ["987654321", "+51 987 654 321", "51987654321", "(51) 987-654-321"])
def test_phone_formats_are_equivalent(raw: str) -> None:
    assert normalize_phone(raw) == "+51987654321"


@pytest.mark.parametrize("raw", ["", "887654321", "98765432", "+1 987654321", "9876543210"])
def test_invalid_phones(raw: str) -> None:
    with pytest.raises(InvalidPhone):
        normalize_phone(raw)


def test_phone_is_masked() -> None:
    assert mask_phone("+51987654690") == "*** *** 690"


@pytest.mark.parametrize(
    ("moment", "code"), [(59, "287082"), (1111111109, "081804"), (2000000000, "279037")]
)
def test_totp_matches_rfc_6238(moment: int, code: str) -> None:
    now = datetime.fromtimestamp(moment, UTC)
    step = matching_step(RFC_SECRET, code, now, 0)
    assert step == moment // 30
    assert matching_step(RFC_SECRET, code, now, step) is None
    assert matching_step(RFC_SECRET, code, now + timedelta(minutes=2), 0) is None
    assert code_for(RFC_SECRET, step) == code


@pytest.mark.parametrize("pin", ["123456", "654321", "111111", "121212", "12345", "abcdef"])
def test_weak_pins(pin: str) -> None:
    with pytest.raises(WeakPin):
        check_pin(pin)


def test_passwords() -> None:
    check_password("un-perro-verde-27", "ana@ejemplo.pe")
    for weak in ("corta", "aaaaaaaaaaaaaa", "ana-2027-clave"):
        with pytest.raises(WeakPassword):
            check_password(weak, "ana@ejemplo.pe")


def test_lock_grows_and_is_capped() -> None:
    locks = [lock_after(count) for count in range(1, 12)]
    assert locks[:4] == [None] * 4
    assert locks[4] == timedelta(minutes=1)
    assert locks[-1] == timedelta(hours=1)


def test_only_higher_roles_manage() -> None:
    assert can_manage("owner", "admin") and can_manage("owner", "cashier")
    assert can_manage("admin", "cashier")
    assert not can_manage("admin", "admin")
    assert not can_manage("admin", "owner")
    assert not can_manage("cashier", "cashier")


@given(st.text(max_size=200))
def test_cipher_round_trip_and_rotation(value: str) -> None:
    row = uuid7()
    old = FieldCipher({1: b"a" * 32})
    sealed = old.seal("customer", "phone_enc", row, value)
    assert (
        FieldCipher({1: b"a" * 32, 2: b"b" * 32}).open("customer", "phone_enc", row, sealed)
        == value
    )
    assert old.seal("customer", "phone_enc", row, value) != sealed


def test_ciphertext_cannot_move_between_rows_or_columns() -> None:
    row = uuid7()
    cipher = FieldCipher({1: b"a" * 32})
    sealed = cipher.seal("customer", "phone_enc", row, "+51987654321")
    with pytest.raises(InvalidTag):
        cipher.open("customer", "phone_enc", uuid7(), sealed)
    with pytest.raises(InvalidTag):
        cipher.open("staff", "email_enc", row, sealed)


def test_index_is_separated_by_purpose() -> None:
    index = BlindIndex(b"k" * 32)
    assert index.digest("phone", "x") != index.digest("email", "x")
    assert index.matches("phone", "x", index.digest("phone", "x"))


def test_password_only_compares_with_long_emails() -> None:
    check_password("un-perro-verde-27", "e@ejemplo.pe")
    check_password("un-perro-verde-27", "un@ejemplo.pe")


@pytest.mark.parametrize("weak", ["password1234", "123456789012", "qwertyuiop12", "Contraseña123"])
def test_common_passwords_are_weak(weak: str) -> None:
    with pytest.raises(WeakPassword):
        check_password(weak, "ana@ejemplo.pe")
