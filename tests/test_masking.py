import pytest

from orion.safety.masking import Masker, luhn_ok


@pytest.fixture
def m():
    return Masker()


@pytest.mark.parametrize(
    "text, kind",
    [
        ("Call me at 9876543210", "phone"),
        ("my number is +91 98765 43210", "phone"),
        ("ping 09876543210 tomorrow", "phone"),
        ("Card 4111 1111 1111 1111 expires soon", "card"),
        ("card no 4111-1111-1111-1111", "card"),
        ("Your OTP is 482913. Do not share it.", "otp"),
        ("verification code: 7731", "otp"),
        ("आपका ओटीपी 556677 है", "otp"),
        ("Aadhaar 2345 6789 0123", "aadhaar"),
        ("my aadhaar number is 234567890123", "aadhaar"),
        ("PAN: ABCDE1234F", "pan"),
    ],
)
def test_sensitive_details_are_masked(m, text, kind):
    masked = m.mask(text)
    assert f"[{kind}-1" in masked
    digits = "".join(ch for ch in text if ch.isdigit())
    assert len(digits) < 4 or digits[-4:] not in masked.replace("ending", "") or kind == "card"


@pytest.mark.parametrize(
    "text",
    [
        "What is 18 percent of 2450?",
        "The meeting is in room 1204 at 3 pm",
        "Population of India is about 1400000000",
        "Order 1234 5678 9012 3456 is not a valid card",  # fails the Luhn check
        "In 2026 the temperature was 29.6 degrees",
        "Pin code 600001",
    ],
)
def test_ordinary_numbers_are_left_alone(m, text):
    assert m.mask(text) == text


def test_card_keeps_only_the_last_four_digits(m):
    masked = m.mask("pay with 4111 1111 1111 1111")
    assert masked == "pay with [card-1 ending 1111]"


def test_same_value_gets_the_same_placeholder_and_unmasks_for_tools(m):
    a = m.mask("call 9876543210")
    b = m.mask("did you call 98765 43210?")
    assert "[phone-1]" in a and "[phone-1]" in b
    assert m.unmask("dial [phone-1] now") == "dial 9876543210 now"
    assert m.unmask_args({"to": "[phone-1]", "n": 3}) == {"to": "9876543210", "n": 3}


def test_unknown_placeholders_are_left_as_they_are(m):
    assert m.unmask("[phone-7]") == "[phone-7]"


def test_forget_empties_the_vault(m):
    m.mask("call 9876543210")
    m.forget()
    assert m.unmask("[phone-1]") == "[phone-1]"


def test_luhn():
    assert luhn_ok("4111111111111111") and not luhn_ok("1234567890123456")


@pytest.mark.parametrize("text", ["My number is 9876-543210", "call 987 654 3210", "it's 98-76-54-32-10"])
def test_phone_numbers_with_dashes_or_spaces_anywhere_are_masked(m, text):
    assert "[phone-1]" in m.mask(text)
