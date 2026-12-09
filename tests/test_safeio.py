"""Safe in-place rewrite: atomic replace, a backup for EVERY run, no symlink
write-through. Covers core.safeio and the three callers (scan, liquibase, pgcheck)."""

import os
import stat

import pytest

from core import liquibase, safeio, scan


def test_rewrite_replaces_content_and_backs_up_the_old_version(tmp_path):
    f = tmp_path / "a.cs"
    f.write_bytes(b"old\r\nline\r\n")
    backup = safeio.rewrite_with_backup(f, "new\r\ntext\r\n", "utf-8")
    assert f.read_bytes() == b"new\r\ntext\r\n"          # no newline translation
    assert backup == tmp_path / "a.cs.bak"
    assert backup.read_bytes() == b"old\r\nline\r\n"


def test_every_run_gets_its_own_backup(tmp_path):
    f = tmp_path / "a.cs"
    f.write_text("v1", encoding="utf-8")
    b1 = safeio.rewrite_with_backup(f, "v2", "utf-8")
    b2 = safeio.rewrite_with_backup(f, "v3", "utf-8")
    assert b1 != b2
    assert b1.read_text(encoding="utf-8") == "v1"
    assert b2.read_text(encoding="utf-8") == "v2"          # the version BEFORE the latest change
    assert f.read_text(encoding="utf-8") == "v3"


def test_no_temp_file_is_left_behind(tmp_path):
    f = tmp_path / "a.cs"
    f.write_text("x", encoding="utf-8")
    safeio.rewrite_with_backup(f, "y", "utf-8")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.cs", "a.cs.bak"]


def test_failed_encode_leaves_file_and_folder_untouched(tmp_path):
    f = tmp_path / "a.sql"
    f.write_bytes("cafe".encode("cp1252"))
    with pytest.raises(UnicodeEncodeError):
        safeio.rewrite_with_backup(f, "snow ☃", "cp1252")
    assert f.read_bytes() == b"cafe"
    assert [p.name for p in tmp_path.iterdir()] == ["a.sql"]


def test_failed_replace_keeps_original_and_cleans_up(tmp_path, monkeypatch):
    f = tmp_path / "a.cs"
    f.write_text("keep me", encoding="utf-8")

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        safeio.rewrite_with_backup(f, "new", "utf-8")
    assert f.read_text(encoding="utf-8") == "keep me"      # never truncated
    assert [p.name for p in tmp_path.iterdir()] == ["a.cs"]


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_refuses_to_write_through_a_symlinked_source(tmp_path):
    target = tmp_path / "real.cs"
    target.write_text("real", encoding="utf-8")
    link = tmp_path / "link.cs"
    link.symlink_to(target)
    with pytest.raises(OSError):
        safeio.rewrite_with_backup(link, "evil", "utf-8")
    assert target.read_text(encoding="utf-8") == "real"


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_dangling_backup_symlink_is_not_written_through(tmp_path):
    f = tmp_path / "a.cs"
    f.write_text("v1", encoding="utf-8")
    victim = tmp_path / "victim.txt"
    (tmp_path / "a.cs.bak").symlink_to(victim)             # pre-planted, dangling
    backup = safeio.rewrite_with_backup(f, "v2", "utf-8")
    assert not victim.exists()
    assert backup != tmp_path / "a.cs.bak"
    assert backup.read_text(encoding="utf-8") == "v1"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_file_mode_is_preserved(tmp_path):
    f = tmp_path / "a.cs"
    f.write_text("x", encoding="utf-8")
    f.chmod(0o640)
    safeio.rewrite_with_backup(f, "y", "utf-8")
    assert stat.S_IMODE(f.stat().st_mode) == 0o640


# ---- the real callers ----------------------------------------------------

def test_second_scan_run_backs_up_the_version_before_it(tmp_path):
    f = tmp_path / "Q.cs"
    f.write_text('class Q { string S = "SELECT TOP 1 a FROM t WITH(NOLOCK)"; }', encoding="utf-8")
    scan.run(tmp_path)
    first = f.read_text(encoding="utf-8")
    assert (tmp_path / "Q.cs.bak").exists()
    # re-introduce T-SQL so a second rewrite happens
    f.write_text(first + '\nclass R { string S = "SELECT TOP 2 b FROM u WITH(NOLOCK)"; }', encoding="utf-8")
    edited = f.read_text(encoding="utf-8")
    scan.run(tmp_path)
    backups = sorted(p for p in tmp_path.iterdir() if ".bak" in p.name)
    assert len(backups) == 2
    assert any(b.read_text(encoding="utf-8") == edited for b in backups)


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_scan_and_liquibase_refuse_symlinked_files(tmp_path):
    from tests.test_liquibase import ADD_COLUMN
    real_cs = tmp_path / "real_cs.txt"
    real_cs.write_text('class Q { string S = "SELECT TOP 1 a FROM t WITH(NOLOCK)"; }', encoding="utf-8")
    link_cs = tmp_path / "Q.cs"
    link_cs.symlink_to(real_cs)
    before_cs = real_cs.read_bytes()
    assert scan._process(link_cs, dry_run=False).status == scan.FAILED
    assert real_cs.read_bytes() == before_cs

    real_sql = tmp_path / "real_sql.txt"
    real_sql.write_text(ADD_COLUMN, encoding="utf-8")
    link_sql = tmp_path / "c.sql"
    link_sql.symlink_to(real_sql)
    before_sql = real_sql.read_bytes()
    assert liquibase._process(link_sql, dry_run=False).status == liquibase.FAILED
    assert real_sql.read_bytes() == before_sql


def test_liquibase_second_run_keeps_a_second_backup(tmp_path):
    from tests.test_liquibase import ADD_COLUMN
    f = tmp_path / "c.sql"
    f.write_text(ADD_COLUMN, encoding="utf-8")
    assert liquibase._process(f, dry_run=False).status == liquibase.CONVERTED
    first = f.read_text(encoding="utf-8")
    f.write_text(first + ADD_COLUMN.split("\n\n", 1)[1].replace("2026-06-10", "2026-07-01"), encoding="utf-8")
    edited = f.read_text(encoding="utf-8")
    assert liquibase._process(f, dry_run=False).status == liquibase.CONVERTED
    backups = [p for p in tmp_path.iterdir() if ".bak" in p.name]
    assert len(backups) == 2
    assert any(b.read_text(encoding="utf-8") == edited for b in backups)
