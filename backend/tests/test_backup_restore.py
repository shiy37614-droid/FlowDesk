"""Test backup format, consistency checks, privilege guards and failure paths without MySQL."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import json
import os
import subprocess

import pytest

from scripts import backup_restore as br

KEY1 = "a" * 32
KEY2 = "b" * 32
ORPHAN = "c" * 32
ABSENT = "d" * 32
TABLES = {
    "tickets": br.TableDigest(rows=3, sha256="1" * 64, schema_sha256="2" * 64),
    "ticket_attachments": br.TableDigest(rows=3, sha256="3" * 64, schema_sha256="4" * 64),
}


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / KEY1).write_bytes(b"active\x00\xff")
    (root / KEY2).write_bytes("归档附件\n".encode())
    (root / ORPHAN).write_bytes(b"preserve orphan")
    required = {k: (root / k).stat().st_size for k in (KEY1, KEY2)}
    # ABSENT represents a deleted attachment row: metadata retained without requiring a binary file.
    snap = ("8.4.13", TABLES, required, {KEY1, KEY2, ABSENT})
    return root, snap


@pytest.fixture
def settings():
    return SimpleNamespace(mysql_database="flowdesk_concurrency_test", mysql_host="127.0.0.1",
                           mysql_port=3306, mysql_user="test_user", mysql_password="do-not-print")


@pytest.fixture
def bundle(tmp_path, monkeypatch, source, settings):
    root, snap = source
    monkeypatch.setattr(br, "snapshot", lambda engine, name: snap)
    monkeypatch.setattr(br, "dump_database", lambda settings, path, mysql_bin: path.write_bytes(
        b"CREATE TABLE sample (id int);\nINSERT INTO sample VALUES(1);\n"))
    destination = tmp_path / "bundle"
    manifest = br.backup(object(), settings, root, destination)
    return destination, manifest


def test_bundle_contains_every_required_file_and_preserves_orphans(bundle, source):
    path, manifest = bundle
    assert br.verify_bundle(path) == manifest
    assert set(manifest.files) == {KEY1, KEY2, ORPHAN}
    assert set(manifest.required_attachments) == {KEY1, KEY2}
    assert manifest.orphan_files == [ORPHAN]
    assert not (path / "attachments" / ABSENT).exists()
    assert (path / "attachments" / KEY2).read_bytes() == (source[0] / KEY2).read_bytes()
    assert "do-not-print" not in (path / "manifest.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", ["sql", "modify", "missing", "extra", "traversal", "extra-root", "size"])
def test_verify_rejects_corrupt_or_unexpected_data(bundle, kind):
    path, manifest = bundle
    if kind == "sql":
        (path / "database.sql").write_bytes(b"bad")
    elif kind == "modify":
        file = path / "attachments" / KEY1
        file.write_bytes(b"x" * file.stat().st_size)
    elif kind == "missing":
        (path / "attachments" / KEY2).unlink()
    elif kind == "extra":
        (path / "attachments" / ("e" * 32)).write_bytes(b"surprise")
    elif kind == "extra-root":
        (path / ".env").write_text("unexpected")
    else:
        raw = manifest.model_dump()
        if kind == "traversal":
            raw["files"]["../escape"] = raw["files"][KEY1]
        else:
            raw["required_attachments"][KEY1] += 1
        (path / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(br.BackupError):
        br.verify_bundle(path)


def test_backup_rejects_existing_destination_and_missing_attachment(tmp_path, source, settings, monkeypatch):
    root, snap = source
    dest = tmp_path / "existing"
    dest.mkdir()
    sentinel = dest / "do-not-overwrite"
    sentinel.write_text("keep")
    monkeypatch.setattr(br, "snapshot", lambda *a: snap)
    monkeypatch.setattr(br, "dump_database", lambda *a: pytest.fail("must not dump invalid source"))
    with pytest.raises(br.BackupError, match="目标已存在"):
        br.backup(object(), settings, root, dest)
    assert sentinel.read_text() == "keep"
    (root / KEY2).unlink()
    with pytest.raises(br.BackupError, match="不一致"):
        br.backup(object(), settings, root, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_backup_refuses_source_and_destination_overlap(source, settings):
    root, _ = source
    with pytest.raises(br.BackupError, match="相互独立"):
        br.backup(object(), settings, root, root / "backup")


def test_unknown_file_detects_incomplete_upload(source):
    root, _ = source
    (root / (f".{KEY1}.tmp")).write_bytes(b"write in progress")
    with pytest.raises(br.BackupError, match="非标准文件"):
        br.scan_attachments(root)


def test_reject_symlink_attachment(tmp_path, source):
    root, _ = source
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside data")
    try:
        (root / ("e" * 32)).symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("OS does not allow symlinks for this account")
    with pytest.raises(br.BackupError, match="符号链接"):
        br.scan_attachments(root)
    assert outside.read_bytes() == b"outside data"


@pytest.mark.parametrize("changed", ["file", "db", "native_error"])
def test_backup_does_not_publish_partial_or_changed_snapshot(tmp_path, source, settings, monkeypatch, changed):
    root, snap = source
    updated = snap
    if changed == "db":
        changed_tables = dict(TABLES, tickets=br.TableDigest(rows=4, sha256="5" * 64, schema_sha256="2" * 64))
        updated = (snap[0], changed_tables, snap[2], snap[3])
    snapshots = iter([snap, updated])
    monkeypatch.setattr(br, "snapshot", lambda *a: next(snapshots))
    def dump(_, path, mysql_bin):
        path.write_bytes(b"partial db")
        if changed == "native_error":
            raise subprocess.CalledProcessError(1, "mysqldump")
        if changed == "file":
            (root / KEY1).write_bytes(b"NEW")
    monkeypatch.setattr(br, "dump_database", dump)
    dest = tmp_path / "out"
    with pytest.raises((br.BackupError, subprocess.CalledProcessError)):
        br.backup(object(), settings, root, dest)
    assert not dest.exists()
    assert not list(tmp_path.glob(".flowdesk-backup-*"))


def test_stable_row_hash_with_types_and_row_boundaries():
    rows = [(1, Decimal("1.00"), datetime(2026, 12, 21, 1, 2, 3), b"\x00\xff", "中文", None),
            (2, Decimal("2.00"), datetime(2026, 12, 21, 1, 2, 4), b"\x01", "text", None)]
    assert br.hash_rows(rows) == br.hash_rows(iter(rows))
    assert br.hash_rows(rows)[0] == 2
    assert br.hash_rows(rows) != br.hash_rows(reversed(rows))
    assert br.hash_rows([("ab", "c")]) != br.hash_rows([("a", "bc")])
    assert br.hash_rows([(b"a",)]) != br.hash_rows([("a",)])
    assert br.schema_digest("CREATE TABLE t(x int) ENGINE=InnoDB AUTO_INCREMENT=3") == br.schema_digest(
        "CREATE TABLE t(x int) ENGINE=InnoDB AUTO_INCREMENT=7")
    assert br.schema_digest("CREATE TABLE t(x int)") != br.schema_digest("CREATE TABLE t(x bigint)")


def test_native_clients_never_put_password_in_command_or_environment(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(br, "resolve_client", lambda name, directory: name)
    monkeypatch.setenv("MYSQL_PWD", "unwanted")
    monkeypatch.setenv("MYSQL_PASSWORD", "unwanted")
    calls = []
    def run(args, **kwargs):
        calls.append((args, kwargs))
        for arg in args:
            if arg.startswith("--result-file="):
                Path(arg.split("=", 1)[1]).write_bytes(b"SQL")
        if "stdin" in kwargs:
            assert kwargs["stdin"].read() == b"SQL"
    monkeypatch.setattr(br.subprocess, "run", run)
    sql = tmp_path / "db.sql"
    br.dump_database(settings, sql, None)
    br.import_database(settings, sql, None)
    for args, kw in calls:
        assert args[1:3] == ["--no-defaults", "--no-login-paths"]
        assert "--password" in args and not any("do-not-print" in arg for arg in args)
        assert "MYSQL_PWD" not in kw["env"] and "MYSQL_PASSWORD" not in kw["env"]
        assert kw["check"]
    assert "--set-gtid-purged=OFF" in calls[0][0]
    assert "--skip-add-drop-table" in calls[0][0]
    assert "--skip-triggers" in calls[0][0]
    assert "--databases" not in calls[0][0] and "--all-databases" not in calls[0][0]
    assert "--binary-mode" in calls[1][0] and "--local-infile=0" in calls[1][0]
    assert "--force" not in calls[1][0]


def test_restore_grants_only_allow_target_schema():
    grants = ["GRANT USAGE ON *.* TO `drill`@`127.0.0.1`",
              "GRANT ALL PRIVILEGES ON `flowdeskrestoretest`.* TO `drill`@`127.0.0.1`"]
    br.restricted_restore_grants(grants, "flowdeskrestoretest", "NONE", "")
    for extra in ["GRANT ALL PRIVILEGES ON *.* TO `drill`@`localhost`",
                  "GRANT SELECT ON `flowdesk`.* TO `drill`@`localhost`",
                  "GRANT `adminrole`@`%` TO `drill`@`localhost`",
                  "GRANT ALL PRIVILEGES ON `flowdeskrestoretest`.* TO `drill`@`localhost` WITH GRANT OPTION"]:
        with pytest.raises(br.BackupError):
            br.restricted_restore_grants(grants + [extra], "flowdeskrestoretest", "NONE", "")
    with pytest.raises(br.BackupError):
        br.restricted_restore_grants(grants, "flowdeskrestoretest", "`r`@`%`", "")
    with pytest.raises(br.BackupError):
        br.restricted_restore_grants(grants, "flowdeskrestoretest", "NONE", "role")
    with pytest.raises(br.BackupError):
        br.restricted_restore_grants(grants[:1], "flowdeskrestoretest", "NONE", "")


def test_restore_target_name_guard_before_connect():
    class Forbidden:
        def connect(self):
            pytest.fail("unsafe target connected")
    for name in ["flowdesk", "flowdesk_concurrency_test", "flowdesk_restore_test", "flowdeskrestoretest-1"]:
        with pytest.raises(br.BackupError, match="恢复目标"):
            br.check_restore_target(Forbidden(), name)


def test_restore_copy_checks_full_database_and_files(bundle, source, settings, tmp_path, monkeypatch):
    path, manifest = bundle
    settings.mysql_database = "flowdeskrestoretest"
    traced = []
    monkeypatch.setattr(br, "check_restore_target", lambda engine, name: traced.append((name, "empty")))
    def import_sql(settings, sql, mysql_bin):
        assert sql != path / "database.sql"  # verified staging copy, never mutable input
        assert br.digest_file(sql) == manifest.sql_dump
        traced.append((settings.mysql_database, "import"))
    monkeypatch.setattr(br, "import_database", import_sql)
    monkeypatch.setattr(br, "snapshot", lambda engine, name: source[1])
    target = tmp_path / "recovered-files"
    result = br.restore(object(), settings, path, target, [source[0]])
    assert result == manifest
    assert traced == [("flowdeskrestoretest", "empty"), ("flowdeskrestoretest", "import")]
    assert br.scan_attachments(target) == manifest.files
    assert br.verify_bundle(path) == manifest


@pytest.mark.parametrize("failure", ["hash", "native"])
def test_restore_failure_does_not_publish_file_directory(bundle, source, settings, tmp_path, monkeypatch, failure):
    path, manifest = bundle
    settings.mysql_database = "flowdeskrestoretest"
    monkeypatch.setattr(br, "check_restore_target", lambda *a: None)
    def importer(*args):
        if failure == "native":
            raise subprocess.CalledProcessError(1, "mysql")
    monkeypatch.setattr(br, "import_database", importer)
    monkeypatch.setattr(br, "snapshot", lambda *args: ("8.4.13", {}, {}, set()))
    target = tmp_path / "failed-restore"
    with pytest.raises(br.BackupError, match="恢复未完成"):
        br.restore(object(), settings, path, target, [source[0]])
    assert not target.exists()
    assert br.verify_bundle(path) == manifest


def test_restore_rejects_source_database_existing_directory_and_live_path(bundle, source, settings, tmp_path, monkeypatch):
    path, _ = bundle
    monkeypatch.setattr(br, "check_restore_target", lambda *a: pytest.fail("unsafe target"))
    with pytest.raises(br.BackupError, match="原数据库"):
        br.restore(object(), settings, path, tmp_path / "restored", [source[0]])
    settings.mysql_database = "flowdeskrestoretest"
    with pytest.raises(br.BackupError, match="目标已存在"):
        br.restore(object(), settings, path, source[0], [source[0]])
    with pytest.raises(br.BackupError, match="相互独立"):
        br.restore(object(), settings, path, source[0] / "restored", [source[0]])


def test_offline_verify_ignores_database_and_env(bundle, monkeypatch):
    path, _ = bundle
    monkeypatch.setenv("MYSQL_DATABASE", "does_not_exist")
    assert br.main(["verify", "--bundle", str(path)]) == 0


@pytest.mark.parametrize("actual,extra,cross,empty,message", [
    ({"tickets": "InnoDB"}, False, False, True, "不是空库"),
    ({"tickets": "MyISAM"}, False, False, False, "非 InnoDB"),
    ({"view": None}, False, False, False, "视图"),
    ({}, True, False, True, "自定义"),
    ({"tickets": "InnoDB"}, False, True, False, "跨数据库外键"),
])
def test_database_object_guards(actual, extra, cross, empty, message):
    class Connection:
        def execute(self, statement, parameters):
            return SimpleNamespace(all=lambda: list(actual.items()))
        def scalar(self, statement, parameters):
            return int(cross) if "KEY_COLUMN_USAGE" in str(statement) else int(extra)
    with pytest.raises(br.BackupError, match=message):
        br.ensure_no_extras(Connection(), "flowdeskrestoretest", empty=empty)


def test_snapshot_row_stream_sqlalchemy_result_context():
    # Exercise the same Result/context pattern without pretending SQLite proves MySQL behavior.
    from sqlalchemy import create_engine
    engine = create_engine("sqlite://")
    with engine.connect() as conn:
        conn.exec_driver_sql("CREATE TABLE t(id INTEGER PRIMARY KEY, name TEXT)")
        conn.exec_driver_sql("INSERT INTO t VALUES(1, 'one'), (2, 'two')")
        with conn.execution_options(stream_results=True).exec_driver_sql("SELECT * FROM t ORDER BY id") as result:
            actual = br.hash_rows(result)
        conn.execution_options(stream_results=False)
        assert actual == br.hash_rows([(1, "one"), (2, "two")])
    engine.dispose()


def test_configurable_attachment_path_and_empty_default(monkeypatch, tmp_path):
    from app.core.config import Settings
    # Settings validity for a new isolated path, or blank to preserve the original default.
    monkeypatch.setenv("ATTACHMENT_STORAGE_DIR", str(tmp_path / "isolated"))
    assert Settings().attachment_storage_dir == tmp_path / "isolated"
    monkeypatch.setenv("ATTACHMENT_STORAGE_DIR", "")
    assert Settings().attachment_storage_dir is None
