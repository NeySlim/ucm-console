"""The words of the reports: English and French, the same keys, English when the language is unknown."""
import json
import logging
import re

import pytest

from tests.support.inventory import sign_in_admin
from tests.support.reports import NATURES, header, pdf_text, post, preview, seed
from ucm_console.reports import texts


@pytest.fixture
def admin(auth, fleet):
    seed(fleet)
    return sign_in_admin(auth).browser


PLURAL_FORMS = {"en": {"one", "other"}, "fr": {"one", "other"}, "de": {"one", "other"}, "es": {"one", "other"},
                "it": {"one", "other"}, "pt": {"one", "other"}, "ru": {"one", "few", "many", "other"},
                "uk": {"one", "few", "many", "other"}, "ja": {"other"}, "zh": {"other"}}
FORM = re.compile(r"_(zero|one|two|few|many|other)$")


def _locale(lang):
    return json.loads((texts._DIR / f"{lang}.json").read_text(encoding="utf-8"))


def _grouped(data):
    groups = {}
    for key, text in data.items():
        match = FORM.search(key)
        groups.setdefault(FORM.sub("", key), {})[match.group(1) if match else None] = text
    return groups


def _written():
    """The languages whose file exists: all ten once the translations are in, en and fr before."""
    return [lang for lang in texts.ALL_LANGUAGES if (texts._DIR / f"{lang}.json").is_file()]


def test_locale_files_have_the_same_keys():
    en = _grouped(_locale("en"))
    assert "en" in _written() and "fr" in _written()
    for lang in _written():
        data = _locale(lang)
        mine = _grouped(data)
        assert set(mine) == set(en), lang
        assert all(isinstance(v, str) and v for v in data.values()), lang
        assert "\u2014" not in "".join(data.values()), lang
        for name, forms in en.items():
            counted = "other" in forms
            # a counted key has the plural forms of the language, the same placeholders in each
            assert set(mine[name]) == (PLURAL_FORMS[lang] if counted else {None}), (lang, name)
            wanted = set(re.findall(r"\{(\w+)\}", forms["other" if counted else None]))
            for form, text in mine[name].items():
                assert set(re.findall(r"\{(\w+)\}", text)) == wanted, (lang, name, form)
    assert not any("CA" in v.split() for v in _locale("fr").values())


def test_a_language_is_offered_only_when_its_file_is_complete():
    assert set(texts.LANGUAGES) == {lang for lang in _written() if texts._complete(lang)}
    assert texts.LANGUAGES[0] == "en" and set(texts.LANGUAGES) <= set(texts.ALL_LANGUAGES)


def test_incomplete_file_is_not_offered(monkeypatch, tmp_path):
    en = _locale("en")
    (tmp_path / "en.json").write_text(json.dumps(en), encoding="utf-8")
    partial = dict(list(en.items())[:-1])
    (tmp_path / "de.json").write_text(json.dumps(partial), encoding="utf-8")
    (tmp_path / "es.json").write_text(json.dumps(en), encoding="utf-8")
    monkeypatch.setattr(texts, "_DIR", tmp_path)
    assert [lang for lang in texts.ALL_LANGUAGES if lang == "en" or texts._complete(lang)] == ["en", "es"]


@pytest.mark.parametrize("lang, expected", [
    ("en", {0: "other", 1: "one", 2: "other"}), ("fr", {0: "one", 1: "one", 2: "other"}),
    ("de", {0: "other", 1: "one", 2: "other"}), ("es", {0: "other", 1: "one", 2: "other"}),
    ("it", {0: "other", 1: "one", 2: "other"}), ("pt", {0: "one", 1: "one", 2: "other"}),
    ("ja", {0: "other", 1: "other", 2: "other"}), ("zh", {0: "other", 1: "other", 2: "other"}),
    ("ru", {0: "many", 1: "one", 2: "few", 4: "few", 5: "many", 11: "many", 12: "many", 21: "one", 22: "few", 25: "many", 111: "many"}),
    ("uk", {0: "many", 1: "one", 3: "few", 5: "many", 11: "many", 14: "many", 21: "one", 24: "few", 100: "many"}),
])
def test_plural_forms_of_each_language(lang, expected):
    assert {n: texts.plural(lang, n) for n in expected} == expected


def test_translator_takes_the_form_of_the_language(monkeypatch, tmp_path):
    (tmp_path / "en.json").write_text(json.dumps({"n_one": "{count} item", "n_other": "{count} items"}), encoding="utf-8")
    (tmp_path / "ru.json").write_text(json.dumps({"n_one": "{count} a", "n_few": "{count} b", "n_many": "{count} c",
                                                  "n_other": "{count} d"}), encoding="utf-8")
    (tmp_path / "ja.json").write_text(json.dumps({"n_other": "{count} j"}), encoding="utf-8")
    monkeypatch.setattr(texts, "_DIR", tmp_path)
    monkeypatch.setattr(texts, "_cache", {})
    ru, ja = texts.translator("ru"), texts.translator("ja")
    assert [ru("n", count=n) for n in (1, 2, 5, 21)] == ["1 a", "2 b", "5 c", "21 a"]
    assert [ja("n", count=n) for n in (1, 3)] == ["1 j", "3 j"]


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_pdf_renders_each_language_without_missing_glyph(admin, caplog, lang):
    # the title and the headers the report really has, read back from the PDF, not a witness sentence
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        data = post(admin, "fleet_posture", "pdf", lang=lang).data
    assert [r.getMessage() for r in caplog.records if r.name.startswith("fpdf")] == []
    body = preview(admin, "fleet_posture", f"?lang={lang}").get_json()["data"]
    assert body["language"] == lang
    text = pdf_text(data)
    assert re.sub(r"\s+", " ", body["title"]) in text
    for item in body["header"]:
        assert re.sub(r"\s+", " ", item["label"]) in text, (lang, item["label"])


def test_french_report(auth, admin, monkeypatch):
    monkeypatch.setattr(texts, "STRICT", True)
    for nature in NATURES:
        body = preview(admin, nature, "?lang=fr").get_json()["data"]
        assert body["language"] == "fr", nature
        assert header(body)["Périmètre"] == "Tout le parc" and "Période" in header(body)
    fr = preview(admin, "fleet_posture", "?lang=fr").get_json()["data"]
    assert fr["title"] == "Posture du parc"
    # the browser's language is used when the interface names none
    resp = admin.get("/api/v1/reports/backup_evidence/preview", headers={"Accept-Language": "fr-FR,fr;q=0.9,en;q=0.5"})
    assert resp.get_json()["data"]["title"] == "Preuve de sauvegarde"
    assert "Posture du parc" in post(admin, "fleet_posture", "csv", lang="fr").data.decode("utf-8")


@pytest.mark.parametrize("asked", ["zz", "ko", "", "fr_FR", "../etc/passwd"])
def test_unknown_language_falls_back_to_english(admin, monkeypatch, asked):
    monkeypatch.setattr(texts, "STRICT", True)
    body = preview(admin, "fleet_posture", f"?lang={asked}").get_json()["data"]
    assert body["language"] == "en" and body["title"] == "Fleet posture"
    resp = admin.get("/api/v1/reports/fleet_posture/preview", headers={"Accept-Language": "ko, sv;q=0.8"})
    assert resp.get_json()["data"]["language"] == "en"
    assert post(admin, "fleet_posture", "csv", lang=5).status_code == 400


@pytest.mark.parametrize("accept, expected", [
    ("fr;q=0, en", "en"), ("fr;q=0", "en"), ("fr-FR;q=0.000,de", "en"), ("FR;Q=0", "en"),
    ("en;q=0.1, fr;q=0.9", "fr"), ("fr;q=0.5, en", "en"), ("fr;q=1", "fr"), ("fr;q=oops", "fr"),
])
def test_accept_language_weights(accept, expected):
    assert texts.resolve(None, accept) == expected
    # the interface's own choice comes first
    assert texts.resolve("fr", accept) == "fr"


def test_french_typography():
    fr = json.loads((texts._DIR / "fr.json").read_text(encoding="utf-8"))
    assert [k for k, v in fr.items() if "'" in v] == []
    # French sets a space before a semicolon
    assert [k for k, v in fr.items() if re.search(r"\S;", v)] == []


def test_list_of_objectives_in_each_language():
    from types import SimpleNamespace

    from ucm_console.reports import backup_evidence
    table = {"default_hours": 168, "objectives": [{"label": "env:prod", "backup_max_age_hours": 24},
                                                  {"label": "env:lab", "backup_max_age_hours": 48}]}
    ctx = SimpleNamespace(instances=[{"labels": ["env:prod", "env:lab"]}])
    ctx.t = texts.translator("fr")
    assert backup_evidence._applied(ctx, table) == "168 h par défaut ; 24 h pour env:prod ; 48 h pour env:lab"
    ctx.t = texts.translator("en")
    assert backup_evidence._applied(ctx, table).count("; ") == 2


@pytest.mark.parametrize("lang, title", [("fr", "Changements depuis novembre 2026"), ("en", "Changes since November 2026")])
def test_changes_since_names_the_month(admin, monkeypatch, lang, title):
    monkeypatch.setattr(texts, "STRICT", True)
    body = preview(admin, "fleet_posture", f"?lang={lang}").get_json()["data"]
    assert [s["title"] for s in body["sections"] if s["key"] == "changes"] == [title]
