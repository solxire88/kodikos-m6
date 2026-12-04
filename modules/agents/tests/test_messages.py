import re

from barn_agents.messages import catalog, message, render

PLACEHOLDER = re.compile(r"\{(\w+)\}")


def test_english_and_arabic_have_the_same_keys_and_placeholders():
    en, ar = catalog("en"), catalog("ar")
    assert en.keys() == ar.keys()
    for key in en:
        assert set(PLACEHOLDER.findall(en[key])) == set(PLACEHOLDER.findall(ar[key])), key


def test_nested_messages_render_first():
    msg = message(
        "agent.explain.headline",
        alert_type=message("agent.alert_type.possible_heat"),
        cow_id="4102",
        severity=message("agent.severity.watch"),
    )
    assert render(msg, "en") == "Possible heat for cow 4102, severity: watch."
    assert render(msg, "ar") == "احتمال شبق للبقرة 4102، الخطورة: مراقبة."


def test_unknown_key_renders_as_the_key_and_missing_param_stays_visible():
    assert render(message("no.such.key"), "en") == "no.such.key"
    assert "{count}" in render(message("agent.explain.notes"), "en")
