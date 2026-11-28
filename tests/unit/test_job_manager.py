from datetime import UTC, datetime
from pathlib import Path

from vcu_studio.core.job_manager import JobManager


def mgr(tmp_path: Path) -> JobManager:
    return JobManager(tmp_path / "data" / "jobs.db", now=lambda: datetime(2026, 11, 28, 12, 0, tzinfo=UTC))


def test_lifecycle(tmp_path: Path) -> None:
    m = mgr(tmp_path)
    job = m.create("render")
    assert job.id == 1 and job.status == "queued" and job.result is None
    m.start(job.id)
    assert m.get(job.id).status == "running"  # type: ignore[union-attr]
    m.finish(job.id, {"video": "x.mp4"})
    done = m.get(job.id)
    assert done is not None and done.status == "done" and done.result == {"video": "x.mp4"} and done.error is None


def test_fail_and_missing(tmp_path: Path) -> None:
    m = mgr(tmp_path)
    j = m.create("upload")
    m.fail(j.id, "boom")
    f = m.get(j.id)
    assert f is not None and f.status == "failed" and f.error == "boom"
    assert m.get(999) is None


def test_list_newest_first_and_limit(tmp_path: Path) -> None:
    m = mgr(tmp_path)
    for k in ("a", "b", "c"):
        m.create(k)
    assert [j.kind for j in m.recent(limit=2)] == ["c", "b"]


def test_logs_after_cursor(tmp_path: Path) -> None:
    m = mgr(tmp_path)
    j = m.create("render")
    m.log(j.id, "one")
    m.log(j.id, "two")
    all_logs = m.logs(j.id)
    assert [t for _, t in all_logs] == ["one", "two"]
    assert [t for _, t in m.logs(j.id, after=all_logs[0][0])] == ["two"]


def test_run_success_and_failure(tmp_path: Path) -> None:
    m = mgr(tmp_path)
    ok = m.run("x", lambda: {"v": 1})
    assert ok.status == "done" and ok.result == {"v": 1}

    def boom() -> dict[str, int]:
        raise RuntimeError("nope")

    bad = m.run("y", boom)
    assert bad.status == "failed" and bad.error == "nope"
    assert any("nope" in t for _, t in m.logs(bad.id))


def test_default_clock(tmp_path: Path) -> None:
    assert JobManager(tmp_path / "j.db").create("k").created.endswith("+00:00")
