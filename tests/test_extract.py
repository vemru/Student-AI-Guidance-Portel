import app.extract as extract


SAMPLE = (
    "  f'k{kkfFkZ;ksa ds lewgksa dh vko';drkvksa dh iw£r ds   To cater to the needs of diverse groups of\n"
    "  izos'k djkrk gSA vkWu&ykbu izos'k ds fy,   throughout the year in four streams.\n"
    "\n\n\n"
    "Registration for Online Admission\n"
)


def test_clean_garbled_text_keeps_english():
    cleaned = extract.clean_garbled_text(SAMPLE)
    assert "To cater to the needs of diverse groups of" in cleaned
    assert "throughout the year in four streams." in cleaned
    assert "Registration for Online Admission" in cleaned
    assert "f'k{kk" not in cleaned
    assert "izos'k" not in cleaned
    assert "\n\n\n\n" not in cleaned


def test_low_text_report_flags_short_page():
    assert extract.low_text_report("short page") == ["chunk: 10 chars"]
    assert extract.low_text_report("a" * 100) == []
    assert extract.low_text_report("a" * 100 + "\fshort") == ["page 2: 5 chars"]
