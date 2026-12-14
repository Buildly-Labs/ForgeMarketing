import sqlite3

from automation.work_proposals import local_workload_snapshot


def test_local_workload_snapshot_reads_counts_only_and_handles_missing(tmp_path):
    focus = tmp_path / "focus.db"
    connection = sqlite3.connect(focus)
    connection.execute("create table item (status text, title text)")
    connection.executemany(
        "insert into item values (?, ?)",
        [("open", "private one"), ("open", "private two"), ("done", "private three")],
    )
    connection.commit()
    connection.close()
    snapshot = local_workload_snapshot(
        focus_db_path=focus, yavin_db_path=tmp_path / "missing.db"
    )
    assert snapshot["focus"] == {"available": True, "open_count": 2}
    assert snapshot["yavin"] == {"available": False, "open_count": None}
    assert snapshot["privacy"] == "counts_only"
    assert "private" not in str(snapshot)
