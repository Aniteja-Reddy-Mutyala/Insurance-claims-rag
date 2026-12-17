import pytest

from src import phi
from src.errors import RedactionError


def test_structured_identifiers_redacted():
    t = ("Call (415) 555-0132 or mail jane.doe@example.com. SSN 912-34-5678, DOB 03/04/1980, "
         "member MBR123456789, lives at 12 Maple St, CA 94110, MRN: 00123456, seen 2023-05-06.")
    out = phi.redact_text(t)
    for raw in ("555-0132", "jane.doe", "912-34-5678", "03/04/1980", "MBR123456789", "12 Maple St", "94110",
                "00123456", "2023-05-06"):
        assert raw not in out
    assert phi.find_phi(out) == []


def test_tokens_are_stable_and_key_dependent(monkeypatch):
    a, b = phi.token("MEMBER", "MBR1"), phi.token("MEMBER", "MBR1")
    assert a == b and a != phi.token("MEMBER", "MBR2")
    monkeypatch.setenv("PHI_TOKEN_KEY", "another-key")
    assert phi.token("MEMBER", "MBR1") != a


def test_field_aware_known_names_and_fragments():
    k = phi.KnownPHI.from_fields("Alex Nguyen", email="alex.nguyen1@example.com")
    out = phi.redact_text("Spoke with alex nguyen; later Nguyen emailed alex.nguyen1@example.com", k)
    assert "nguyen" not in out.lower() and "alex" not in out.lower()


def test_redaction_is_idempotent():
    once = phi.redact_text("SSN 912-34-5678 call 415-555-0132")
    assert phi.redact_text(once) == once


def test_cue_based_names():
    out = phi.redact_text("Dr. Lopez saw Patient John Smith today")
    assert "Lopez" not in out and "Smith" not in out


@pytest.mark.parametrize("bad", [123, b"bytes", ["x"], object()])
def test_non_string_fails_closed(bad):
    with pytest.raises(RedactionError):
        phi.redact_text(bad)
    assert phi.safe_redact(bad) == phi.WITHHELD


def test_none_is_empty_and_assert_clean():
    assert phi.redact_text(None) == ""
    with pytest.raises(RedactionError):
        phi.assert_clean("ssn 912-34-5678")
    assert phi.assert_clean("Claim CLM0000001 billed $1,234.56 CPT 99213 ICD-10 E11.9") 


def test_codes_and_amounts_not_flagged():
    assert phi.find_phi("Claim CLM0000123 NPI4273037212 ICD-10 J45.909 CPT 94640 paid $12,345.67 month 2021-03") == []


def test_mask_and_age_band():
    assert phi.mask_ssn("912-34-5678") == "***-**-5678"
    assert phi.mask_ssn("") == "***-**-****"
    assert phi.age_band(47) == "40-49" and phi.age_band(95) == "90+" and phi.age_band(None) == "unknown"
