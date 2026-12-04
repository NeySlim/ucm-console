"""The words of the reports: English and French, the same keys, English when the language is unknown."""
import json
import re

import pytest

from tests.support.inventory import sign_in_admin
from tests.support.reports import NATURES, header, post, preview, seed
from ucm_console.reports import texts


@pytest.fixture
def admin(auth, fleet):
    seed(fleet)
    return sign_in_admin(auth).browser


def test_locale_files_have_the_same_keys():
    en, fr = (json.loads((texts._DIR / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "fr"))
    assert set(en) == set(fr)
    assert all(isinstance(v, str) and v for v in (*en.values(), *fr.values()))
    # the same placeholders in both languages
    for key in en:
        assert set(re.findall(r"\{(\w+)\}", en[key])) == set(re.findall(r"\{(\w+)\}", fr[key])), key
    assert not any("\u2014" in v for v in (*en.values(), *fr.values()))
    assert not any("CA" in fr[k].split() for k in fr)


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


@pytest.mark.parametrize("asked", ["zz", "ja", "", "fr_FR", "../etc/passwd"])
def test_unknown_language_falls_back_to_english(admin, monkeypatch, asked):
    monkeypatch.setattr(texts, "STRICT", True)
    body = preview(admin, "fleet_posture", f"?lang={asked}").get_json()["data"]
    assert body["language"] == "en" and body["title"] == "Fleet posture"
    resp = admin.get("/api/v1/reports/fleet_posture/preview", headers={"Accept-Language": "ja, de;q=0.8"})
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
