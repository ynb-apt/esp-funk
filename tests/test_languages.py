"""Languages and band plans: complete translations, numbers, and the differences between Europe and North America."""
import ast
import re
from pathlib import Path

import pytest
from helpers import wait_for

from esp_funk import bands, i18n, look, packets, pulse, scene
from esp_funk.engine import DemoSource, Engine, Settings


@pytest.fixture(autouse=True)
def back_to_english():
    yield
    i18n.use("en"), bands.use("eu")


def marked_texts():
    """Every text in the source code that is wrapped in tr() or N_()."""
    found = {"d MMM yyyy, HH:mm"}
    for file in Path(i18n.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text("utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("tr", "N_") and node.args:
                if isinstance(node.args[0], ast.Constant):
                    found.add(node.args[0].value)
    return found


@pytest.mark.parametrize("code", sorted(i18n.CATALOGS))
def test_translation_is_complete(code):
    texts, marked = i18n.CATALOGS[code]["texts"], marked_texts()
    assert not marked - texts.keys(), "these texts are not translated yet"
    assert not texts.keys() - marked, "these texts are no longer used"
    for text, translation in texts.items():
        assert translation.strip() and sorted(re.findall(r"{\w+}", text)) == sorted(re.findall(r"{\w+}", translation)), text


@pytest.mark.parametrize("code", sorted(i18n.NAMES))
def test_numbers_can_be_typed_the_way_they_are_shown(code):
    i18n.use(code)
    assert look.parse_mhz(look.num(1883.52, 2)) == pytest.approx(1_883.52e6)
    assert look.width_text(2e6) == "2 MHz" and look.trim(2.5) == f"2{i18n.decimal}5"
    assert i18n.moment(1_800_000_000)[-3] == ":"


def test_unknown_language_falls_back_to_english():
    i18n.use("xx")
    assert i18n.language == "en" and i18n.tr("Gain") == "Gain"
    assert i18n.system() in i18n.NAMES and bands.system() in bands.REGIONS


@pytest.mark.parametrize("key", bands.REGIONS)
def test_band_plans_are_sorted_and_cover_the_tips(key):
    bands.use(key)
    plan = bands.here.plan
    assert all(a[0] < a[1] <= b[0] for a, b in zip(plan, plan[1:])) and {b[4] for b in plan} <= bands.TINT.keys()
    for tip in bands.tips():
        for _, mhz in tip.targets:
            assert bands.F_MIN <= mhz * 1e6 <= bands.F_MAX and bands.describe(mhz * 1e6) != "No known service"
    for n, hz in bands.here.dect.items():
        assert bands.dect_channel(hz + 3e5) == (n, hz) and packets.reader(hz) is packets.read_dect


def test_dect_in_north_america():
    bands.use("na")
    assert bands.describe(1_924.992e6) == "Cordless phones (DECT 6.0), channel 25" and not packets.reader(1_890e6)
    assert bands.snap(1_925.3e6) == 1_924.992e6 and bands.auto_step("wide", "AM", 1_928.4e6) == 1_728_000
    assert "channel 25 at 1924.992 MHz" in pulse.explain({"period": 10.0, "pulses": 20}, 1_925e6)
    assert "DECT" not in pulse.explain({"period": 10.0, "pulses": 20}, 1_890e6)
    assert bands.short_name(2_472e6) == "Wi-Fi · Bluetooth"                 # channel 13 is not used there


@pytest.mark.parametrize("period,text", [(1000 / 60, "60 Hz mains"), (20, "50 Hz mains"), (102.4, "Wi-Fi")])
def test_rhythms_are_explained(period, text):
    assert text in pulse.explain({"period": period, "pulses": 20}, 2_450e6)


def test_practice_mode_follows_the_band_plan():
    bands.use("na")
    found = []
    e = Engine(DemoSource, Settings(view="pulse", tune=float(scene.stations()[-1][0])), lambda kind, x: None)
    try:
        assert wait_for(lambda: found.extend(e.packets) or found, 12)
    finally:
        e.stop()
