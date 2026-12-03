from tests.support.audit import execute, put_content, rows, verify, write


def test_chain_verifies(app):
    verdict = verify(app)
    assert verdict.valid and verdict.count == 0 and verdict.first_bad_rank is None

    write(app, 6)
    verdict = verify(app)
    assert verdict.valid, verdict
    assert verdict.count == 6
    assert verdict.first_bad_rank is None
    stored = rows(app)
    assert [r["rank"] for r in stored] == [1, 2, 3, 4, 5, 6]
    assert stored[0]["prev_hash"] == "0" * 64
    assert all(stored[i]["prev_hash"] == stored[i - 1]["hash"] for i in range(1, 6))


def test_edited_entry_is_found_at_its_rank(app):
    write(app, 6)
    execute(app, "UPDATE audit_log SET details = :d WHERE rank = 4", {"d": '{"i":99}'})
    verdict = verify(app)
    assert not verdict.valid
    assert verdict.first_bad_rank == 4

    execute(app, "UPDATE audit_log SET actor = 'someone' WHERE rank = 2")
    assert verify(app).first_bad_rank == 2

    # a hash rewritten in place is found at its own rank, not only at the next link
    execute(app, "UPDATE audit_log SET hash = :h WHERE rank = 1", {"h": "f" * 64})
    assert verify(app).first_bad_rank == 1


def test_deleted_entry_is_found(app):
    write(app, 6)
    execute(app, "DELETE FROM audit_log WHERE rank = 3")
    verdict = verify(app)
    assert not verdict.valid
    assert verdict.first_bad_rank == 3


def test_deleted_entry_is_found_when_ranks_are_closed_up(app):
    write(app, 6)
    execute(app, "DELETE FROM audit_log WHERE rank = 3")
    for rank in (4, 5, 6):
        execute(app, "UPDATE audit_log SET rank = :n WHERE rank = :r", {"n": rank - 1, "r": rank})
    execute(app, "UPDATE audit_head SET rank = 5")
    assert verify(app).first_bad_rank == 3


def test_deleted_last_entry_is_found(app):
    write(app, 6)
    execute(app, "DELETE FROM audit_log WHERE rank = 6")
    verdict = verify(app)
    assert not verdict.valid
    assert verdict.first_bad_rank == 6


def test_entry_beyond_the_head_is_found(app):
    write(app, 3)
    last = rows(app)[-1]
    execute(app, "INSERT INTO audit_log (rank, occurred_at, actor, action, result, prev_hash, hash) "
                 "VALUES (4, :t, 'x', 'probe_written', 'ok', :p, :h)",
            {"t": last["occurred_at"], "p": last["hash"], "h": "a" * 64})
    assert verify(app).first_bad_rank == 4


def test_reordered_entries_are_found(app):
    write(app, 6)
    stored = {r["rank"]: r for r in rows(app)}
    put_content(app, 3, stored[4])
    put_content(app, 4, stored[3])
    verdict = verify(app)
    assert not verdict.valid
    assert verdict.first_bad_rank == 3

    # the visible links patched to follow the new order: the hashes still tell
    execute(app, "UPDATE audit_log SET prev_hash = :p WHERE rank = 3", {"p": stored[2]["hash"]})
    execute(app, "UPDATE audit_log SET prev_hash = :p WHERE rank = 4", {"p": stored[4]["hash"]})
    execute(app, "UPDATE audit_log SET prev_hash = :p WHERE rank = 5", {"p": stored[3]["hash"]})
    verdict = verify(app)
    assert not verdict.valid
    assert verdict.first_bad_rank == 3
