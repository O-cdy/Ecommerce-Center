from analytics.variant_label import build_variant_label


def test_option1_join():
    raw = {"option1": "DELTA 3 Plus + 1x220W Lightweight Solar Panel"}
    assert build_variant_label(raw, "EcoFlow DELTA 3 Plus Solar Generator").startswith("DELTA 3 Plus")


def test_json_string_and_default_title():
    assert build_variant_label('{"option1":"Default Title"}', "Anything") == ""
    assert build_variant_label('{"option1":" Black ","option2":"256G"}', "X") == "Black / 256G"


def test_same_as_title_suppressed():
    assert build_variant_label({"option1": "Jackery Explorer 300"}, "Jackery Explorer 300") == ""
    assert build_variant_label({"option1": " jackery explorer 300 "}, "Jackery Explorer 300") == ""


def test_empty_and_noise():
    assert build_variant_label(None, "T") == ""
    assert build_variant_label({}, "T") == ""
    assert build_variant_label("", "T") == ""
