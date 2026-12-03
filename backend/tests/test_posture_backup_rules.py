"""Backups: not scheduled or failed is an action; scheduled without any archive is watched; skipped is no failure."""
from tests.support.posture import data, judge, verdict, view


def _backup(**block):
    return judge(view(answer=data(**{f"backup.{k}": v for k, v in block.items()})), objective_hours=24)


def test_scheduled_without_any_archive_is_watch():
    posture = _backup(last_archive_at=None, last_outcome=None, last_outcome_at=None)
    assert verdict(posture, "backup") == ("watch", "backup_no_archive_yet")
    assert posture["dimensions"]["backup"]["params"] == {"objective_hours": 24}


def test_scheduled_without_archive_and_failed_run_is_action():
    assert verdict(_backup(last_archive_at=None, last_outcome="failed"), "backup") == ("action", "backup_failed")


def test_not_scheduled_is_action():
    assert verdict(_backup(scheduled=False), "backup") == ("action", "backup_not_scheduled")
    assert verdict(_backup(scheduled=False, last_archive_at=None), "backup") == ("action", "backup_not_scheduled")


def test_skipped_outcome_is_not_a_failure():
    assert verdict(_backup(last_outcome="skipped"), "backup") == ("ok", "backup_ok")
    assert verdict(_backup(last_outcome="skipped", last_archive_at=None), "backup") == (
        "watch", "backup_no_archive_yet")
