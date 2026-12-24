"""FlowDesk cold backup, offline verification and isolated MySQL restore drill.

Run from backend. Native MySQL clients prompt for passwords; never pass passwords on argv.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import SQLAlchemyError

KEY = re.compile(r"[0-9a-f]{32}")
DB_NAME = re.compile(r"[A-Za-z0-9_]{1,64}")
RESTORE_NAME = re.compile(r"flowdeskrestoretest[a-z0-9]{0,12}")
FORMAT = 1
CHUNK = 1024 * 1024
DRILL_SOURCE = "flowdesk_concurrency_test"


class BackupError(RuntimeError):
    pass


class FileDigest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class TableDigest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rows: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    format_version: int
    created_utc: str
    source_database: str
    mysql_version: str
    sql_dump: FileDigest
    tables: dict[str, TableDigest]
    files: dict[str, FileDigest]
    required_attachments: dict[str, int]
    orphan_files: list[str]

    @model_validator(mode="after")
    def validate_contents(self):
        if self.format_version != FORMAT or not DB_NAME.fullmatch(self.source_database):
            raise ValueError("Unsupported backup format or database name")
        if not self.tables or self.sql_dump.size <= 0:
            raise ValueError("Empty database backup")
        if any(not DB_NAME.fullmatch(n) for n in self.tables):
            raise ValueError("Unexpected table name")
        if any(not KEY.fullmatch(k) for k in self.files):
            raise ValueError("Invalid attachment path")
        if any(not KEY.fullmatch(k) or v <= 0 for k, v in self.required_attachments.items()):
            raise ValueError("Invalid required attachment metadata")
        for k, size in self.required_attachments.items():
            if k not in self.files or self.files[k].size != size:
                raise ValueError("Missing attachment or size mismatch")
        if len(set(self.orphan_files)) != len(self.orphan_files) or any(k not in self.files for k in self.orphan_files):
            raise ValueError("Invalid orphan file list")
        if set(self.orphan_files) & set(self.required_attachments):
            raise ValueError("Required attachment cannot be orphaned")
        return self


def _path(path: Path | str) -> Path:
    # Resolve once, but do not silently follow an input root that is itself a link/junction.
    p = Path(path).expanduser().absolute()
    if os.path.lexists(p):
        _reject_link(p)
    return p.resolve()


def _reject_link(path: Path) -> None:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise BackupError("不支持符号链接、目录联接或重解析点：" + path.name)


def require_directory(path: Path) -> None:
    if not path.is_dir():
        raise BackupError(f"目录不存在或不可用：{path}")
    _reject_link(path)


def separate_paths(a: Path, b: Path) -> None:
    a, b = a.resolve(), b.resolve()
    if a == b or a.is_relative_to(b) or b.is_relative_to(a):
        raise BackupError("源目录、目标目录和正式附件目录必须相互独立。")


def new_destination(path: Path) -> Path:
    p = _path(path)
    if os.path.lexists(p):
        raise BackupError(f"目标已存在，不覆盖：{p}")
    return p


def digest_file(path: Path) -> FileDigest:
    _reject_link(path)
    if not path.is_file():
        raise BackupError("备份只接受普通文件：" + path.name)
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            h.update(chunk)
            size += len(chunk)
    return FileDigest(size=size, sha256=h.hexdigest())


def scan_attachments(root: Path) -> dict[str, FileDigest]:
    require_directory(root)
    result = {}
    for path in sorted(root.iterdir(), key=lambda p: p.name):
        if not KEY.fullmatch(path.name):
            raise BackupError("附件目录含非标准文件（例如上传临时文件），请先停写并核查：" + path.name)
        result[path.name] = digest_file(path)
    return result


def validate_required(files: dict[str, FileDigest], required: dict[str, int]) -> None:
    for key, size in required.items():
        if not KEY.fullmatch(key) or key not in files or files[key].size != size:
            raise BackupError(f"附件元数据与文件不一致，缺失或大小异常：{key}")


def copy_attachments(source: Path, target: Path, expected: dict[str, FileDigest]) -> None:
    require_directory(source)
    target.mkdir(exist_ok=False)
    for key, info in expected.items():
        if not KEY.fullmatch(key):
            raise BackupError("非法附件路径。")
        src, dest = source / key, target / key
        _reject_link(src)
        if not src.is_file():
            raise BackupError("附件文件不可用：" + key)
        shutil.copyfile(src, dest)
        if digest_file(dest) != info:
            raise BackupError("复制文件哈希不一致：" + key)


def verify_bundle(bundle: Path | str) -> Manifest:
    root = _path(bundle)
    require_directory(root)
    if {p.name for p in root.iterdir()} != {"manifest.json", "database.sql", "attachments"}:
        raise BackupError("备份包缺少必要文件或存在额外文件；不接受不完整备份。")
    manifest_path = root / "manifest.json"
    _reject_link(manifest_path)
    if not manifest_path.is_file() or manifest_path.stat().st_size > 64 * 1024 * 1024:
        raise BackupError("备份清单不可用或异常过大。")
    try:
        manifest = Manifest.model_validate_json(manifest_path.read_bytes())
    except ValidationError as exc:
        raise BackupError("备份清单不符合格式要求。") from exc
    if digest_file(root / "database.sql") != manifest.sql_dump:
        raise BackupError("数据库 SQL 文件哈希或大小不符。")
    files = scan_attachments(root / "attachments")
    if files != manifest.files:
        raise BackupError("附件文件列表、大小或哈希不一致。")
    validate_required(files, manifest.required_attachments)
    return manifest


def _canonical(value):
    """Portable deterministic representation of MySQL raw row values."""
    if isinstance(value, Decimal):
        return {"decimal": str(value)}
    if isinstance(value, (datetime, date, time)):
        return {type(value).__name__: value.isoformat()}
    if isinstance(value, timedelta):
        return {"timedelta": [value.days, value.seconds, value.microseconds]}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"binary": base64.b64encode(bytes(value)).decode("ascii")}
    raise TypeError("Unsupported MySQL value type: " + type(value).__name__)


def hash_rows(rows) -> tuple[int, str]:
    h = hashlib.sha256()
    count = 0
    for row in rows:
        encoded = json.dumps(list(row), ensure_ascii=False, separators=(",", ":"),
                             allow_nan=False, default=_canonical).encode("utf-8")
        h.update(len(encoded).to_bytes(8, "big"))
        h.update(encoded)
        count += 1
    return count, h.hexdigest()


def schema_digest(ddl: str) -> str:
    # The engine can adjust its next auto-increment counter after replay; verify DDL, rows and keys.
    ddl = re.sub(r"\sAUTO_INCREMENT=\d+\b", "", ddl)
    return hashlib.sha256(ddl.encode("utf-8")).hexdigest()


def checked_database(conn, expected: str) -> None:
    if not DB_NAME.fullmatch(expected):
        raise BackupError("数据库名称只允许字母、数字、下划线。")
    if conn.scalar(text("SELECT DATABASE()")) != expected:
        raise BackupError("实际连接数据库与明确指定的名称不一致。")


def ensure_no_extras(conn, name: str, *, empty: bool = False) -> set[str]:
    # FlowDesk has ordinary InnoDB tables, not views, routines, events, cross-schema FKs or triggers.
    actual = dict(conn.execute(text(
        "SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA=:name"
    ), {"name": name}).all())
    if any(value != "InnoDB" for value in actual.values()):
        raise BackupError("发现非 InnoDB 表或视图，本版备份拒绝继续。")
    for area, col in (("TRIGGERS", "TRIGGER_SCHEMA"), ("ROUTINES", "ROUTINE_SCHEMA"), ("EVENTS", "EVENT_SCHEMA")):
        if conn.scalar(text(f"SELECT COUNT(*) FROM information_schema.{area} WHERE {col}=:name"), {"name": name}):
            raise BackupError(f"发现自定义 {area}，本版不支持其自动备份/恢复。")
    if conn.scalar(text(
        "SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE "
        "WHERE TABLE_SCHEMA=:name AND REFERENCED_TABLE_SCHEMA IS NOT NULL "
        "AND REFERENCED_TABLE_SCHEMA<>:name"
    ), {"name": name}):
        raise BackupError("发现跨数据库外键，拒绝自动恢复。")
    if empty and actual:
        raise BackupError("恢复目标库不是空库；禁止覆盖或删除现有表。")
    return set(actual)


def snapshot(engine, expected: str):
    from app.db.base import Base
    import app.models  # registers all FlowDesk models
    from scripts.check_schema import check_schema

    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        checked_database(conn, expected)
        actual = ensure_no_extras(conn, expected)
        required_tables = set(Base.metadata.tables)
        if not required_tables <= actual or actual - required_tables - {"alembic_version"}:
            raise BackupError("数据库表集合与当前 FlowDesk 模型不匹配。请先检查迁移。")
        if check_schema(conn):
            raise BackupError("数据库结构检查未通过。请先执行 scripts.check_schema。")
        mysql_version = str(conn.scalar(text("SELECT VERSION()")))
        inspector = inspect(conn)
        tables = {}
        quote = conn.dialect.identifier_preparer.quote
        for name in sorted(actual):
            pk = inspector.get_pk_constraint(name)["constrained_columns"]
            if not pk:
                raise BackupError("表缺少主键，无法稳定核对数据：" + name)
            ddl = conn.exec_driver_sql(f"SHOW CREATE TABLE {quote(name)}").one()[1]
            order = ", ".join(quote(c) for c in pk)
            with conn.execution_options(stream_results=True).exec_driver_sql(
                f"SELECT * FROM {quote(name)} ORDER BY {order}"
            ) as result:
                rows, digest = hash_rows(result)
            conn.execution_options(stream_results=False)
            tables[name] = TableDigest(rows=rows, sha256=digest, schema_sha256=schema_digest(ddl))
        required = {}
        all_keys = set()
        for key, size, deleted_at in conn.execute(text("SELECT storage_key,file_size,deleted_at FROM ticket_attachments")):
            if not KEY.fullmatch(key) or size <= 0 or key in all_keys:
                raise BackupError("发现非法或重复附件元数据。")
            all_keys.add(key)
            # Ticket deletion does not delete attachment binaries. Only attachment deletion makes a file optional.
            if deleted_at is None:
                required[key] = int(size)
        return mysql_version, tables, required, all_keys


def resolve_client(name: str, directory: Path | None = None) -> str:
    if directory is not None:
        executable = directory / (name + ".exe" if os.name == "nt" else name)
        if executable.is_file():
            return str(executable.resolve())
    else:
        executable = shutil.which(name)
        if executable:
            return executable
    raise BackupError(f"未找到 {name}。将 MySQL bin 加入 PATH 或指定 --mysql-bin。")


def client_args(name: str, settings, mysql_bin: Path | None = None) -> list[str]:
    # Native password prompt only. Do not send credentials via argv, files, logs or MYSQL_PWD.
    return [resolve_client(name, mysql_bin), "--no-defaults", "--no-login-paths",
            "--protocol=TCP", f"--host={settings.mysql_host}", f"--port={settings.mysql_port}",
            f"--user={settings.mysql_user}", "--password", "--default-character-set=utf8mb4"]


def native_environment() -> dict[str, str]:
    omit = {"MYSQL_PWD", "MYSQL_PASSWORD", "JWT_SECRET_KEY", "SMTP_PASSWORD", "AI_API_KEY"}
    return {key: value for key, value in os.environ.items() if key.upper() not in omit}


def dump_database(settings, target: Path, mysql_bin: Path | None) -> None:
    args = client_args("mysqldump", settings, mysql_bin) + [
        "--single-transaction", "--quick", "--skip-lock-tables", "--skip-add-locks",
        "--skip-disable-keys", "--skip-add-drop-table", "--skip-triggers",
        "--no-tablespaces", "--set-gtid-purged=OFF", "--hex-blob",
        f"--result-file={target}", settings.mysql_database,
    ]
    print("mysqldump 将提示数据库密码（输入不会显示）。", flush=True)
    subprocess.run(args, check=True, env=native_environment())
    if not target.is_file() or target.stat().st_size == 0:
        raise BackupError("mysqldump 没有产生有效 SQL 文件。")


def import_database(settings, sql: Path, mysql_bin: Path | None) -> None:
    args = client_args("mysql", settings, mysql_bin) + [
        "--binary-mode", "--local-infile=0", f"--database={settings.mysql_database}",
    ]
    print("mysql 将提示专用恢复账号的密码（输入不会显示）。", flush=True)
    with sql.open("rb") as source:
        subprocess.run(args, stdin=source, check=True, env=native_environment())


def backup(engine, settings, source: Path, output: Path, mysql_bin: Path | None = None) -> Manifest:
    if not DB_NAME.fullmatch(settings.mysql_database):
        raise BackupError("数据库名称非法。")
    source = _path(source)
    output = new_destination(output)
    separate_paths(source, output)
    require_directory(source)
    # Inspect before creating a backup directory or launching native MySQL commands.
    before = snapshot(engine, settings.mysql_database)
    files = scan_attachments(source)
    version, tables, required, all_keys = before
    validate_required(files, required)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".flowdesk-backup-", dir=output.parent) as temporary:
        stage = Path(temporary) / "bundle"
        stage.mkdir()
        dump_database(settings, stage / "database.sql", mysql_bin)
        copy_attachments(source, stage / "attachments", files)
        if snapshot(engine, settings.mysql_database) != before or scan_attachments(source) != files:
            raise BackupError("备份期间检测到数据库或附件变化，已中止；请暂停所有写入后重试。")
        manifest = Manifest(
            format_version=FORMAT, created_utc=datetime.now(timezone.utc).isoformat(),
            source_database=settings.mysql_database, mysql_version=version,
            sql_dump=digest_file(stage / "database.sql"), tables=tables, files=files,
            required_attachments=required, orphan_files=sorted(set(files) - all_keys),
        )
        (stage / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        verify_bundle(stage)
        if os.path.lexists(output):
            raise BackupError("目标已存在，不覆盖。")
        stage.rename(output)
    return manifest


def restricted_restore_grants(grants: list[str], database: str, current_role: str, mandatory_roles: str) -> None:
    if current_role != "NONE" or mandatory_roles:
        raise BackupError("恢复账号不得激活角色或继承必选角色。")
    scoped = False
    for grant in grants:
        stmt = grant.split(" TO ", 1)[0]
        if "WITH GRANT OPTION" in grant.upper():
            raise BackupError("恢复账号不能有授权权限。")
        if stmt == "GRANT USAGE ON *.*":
            continue
        if re.fullmatch(r"GRANT [A-Z_, ]+ ON (?:`" + re.escape(database) + r"`|" + re.escape(database) + r")\.\*", stmt):
            scoped = True
            continue
        raise BackupError("恢复账号权限超出独立恢复库（或有其他角色）。禁止使用 root/全局权限账号导入。")
    if not scoped:
        raise BackupError("恢复账号缺少目标库专用授权。")


def check_restore_target(engine, name: str) -> None:
    if not RESTORE_NAME.fullmatch(name):
        raise BackupError("恢复目标必须为 flowdeskrestoretest 或其数字/小写字母后缀独立库。")
    with engine.connect() as conn:
        checked_database(conn, name)
        grants = list(conn.exec_driver_sql("SHOW GRANTS FOR CURRENT_USER()").scalars())
        role, mandatory = conn.exec_driver_sql("SELECT CURRENT_ROLE(), @@GLOBAL.mandatory_roles").one()
        restricted_restore_grants(grants, name, role, mandatory)
        ensure_no_extras(conn, name, empty=True)


def restore(engine, settings, bundle: Path, attachments: Path, protected: list[Path],
            mysql_bin: Path | None = None) -> Manifest:
    bundle = _path(bundle)
    manifest = verify_bundle(bundle)
    name = settings.mysql_database
    if manifest.source_database.casefold() == name.casefold():
        raise BackupError("禁止将备份恢复到原数据库。")
    attachments = new_destination(attachments)
    separate_paths(bundle, attachments)
    for path in protected:
        separate_paths(attachments, path)
    check_restore_target(engine, name)
    attachments.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".flowdesk-restore-", dir=attachments.parent) as temporary:
        staged = Path(temporary) / "attachments"
        copy_attachments(bundle / "attachments", staged, manifest.files)
        # Verify the SQL again after file copying; only restore a locally produced, trusted bundle.
        verify_bundle(bundle)
        staged_sql = Path(temporary) / "database.sql"
        shutil.copyfile(bundle / "database.sql", staged_sql)
        if digest_file(staged_sql) != manifest.sql_dump:
            raise BackupError("恢复前 SQL 复制校验失败。")
        try:
            import_database(settings, staged_sql, mysql_bin)
            _, tables, required, all_keys = snapshot(engine, name)
            if (tables != manifest.tables or required != manifest.required_attachments
                    or sorted(set(manifest.files) - all_keys) != manifest.orphan_files):
                raise BackupError("恢复后的表结构、行内容哈希或附件元数据不一致。")
            if scan_attachments(staged) != manifest.files:
                raise BackupError("恢复附件校验失败。")
            if os.path.lexists(attachments):
                raise BackupError("恢复目录已存在，不覆盖。")
            staged.rename(attachments)
        except Exception as exc:
            # MySQL DDL is not atomic. Never DROP/retry-overwrite a failed restore target.
            reason = str(exc) if isinstance(exc, BackupError) else type(exc).__name__
            raise BackupError(f"恢复未完成（{reason}）；目标测试库可能存在部分表。请保留诊断，不要重试覆盖。") from exc
    return manifest


def prepare_drill(engine, settings, root: Path, protected: list[Path]) -> None:
    from app.db.session import SessionLocal
    from app.models import AutomationRule, Category, Role, TicketAttachment, User
    from app.schemas.ticket import TicketCreate
    from app.services.ticket_deletion import delete_ticket
    from app.services.ticket_service import create_ticket

    if settings.mysql_database != DRILL_SOURCE or settings.smtp_enabled or settings.ai_enabled:
        raise BackupError("准备样本仅限 flowdesk_concurrency_test，SMTP/AI 必须关闭。")
    root = _path(root)
    for path in protected:
        separate_paths(root, path)
    _, _, required, _ = snapshot(engine, DRILL_SOURCE)
    with SessionLocal() as db:
        names = db.scalars(select(User.username)).all()
        if not names or any(not n.startswith(("l05_", "l06_")) for n in names):
            raise BackupError("不是 L05 专用验收数据，拒绝写入样本。")
        if db.scalar(select(User.id).where(User.email.is_not(None)).limit(1)) is not None:
            raise BackupError("发现通知邮箱，拒绝写入样本。")
        if db.scalar(select(AutomationRule.id).where(AutomationRule.is_enabled.is_(True)).limit(1)) is not None:
            raise BackupError("测试库存在启用自动化规则。")
        actor = db.scalar(select(User).join(Role).where(Role.code == "USER", User.is_active.is_(True)).limit(1))
        admin = db.scalar(select(User).join(Role).where(Role.code == "ADMIN", User.is_active.is_(True)).limit(1))
        category = db.scalar(select(Category.id).limit(1))
        if actor is None or admin is None or category is None:
            raise BackupError("缺少 L05 测试账号或分类。")
        root.mkdir(parents=True, exist_ok=True)
        validate_required(scan_attachments(root), required)
        try:
            t1 = create_ticket(db, TicketCreate(title="L06 备份演练-有效工单",
                                      description="仅限独立测试库", category_id=category), actor)
            t2 = create_ticket(db, TicketCreate(title="L06 备份演练-归档工单",
                                      description="归档仍需备份对应附件", category_id=category), actor)
            for ticket, filename, payload in (
                (t1, "备份验证.txt", "FlowDesk 附件恢复验证\n".encode("utf-8")),
                (t2, "归档文件.bin", bytes(range(256))),
            ):
                key = uuid4().hex
                path = root / key
                with path.open("xb") as out:
                    out.write(payload)
                db.add(TicketAttachment(ticket_id=ticket.id, uploader_id=actor.id, original_filename=filename,
                        storage_key=key, content_type="application/octet-stream", file_size=len(payload)))
            db.add(TicketAttachment(ticket_id=t1.id, uploader_id=actor.id, original_filename="已删除.txt",
                    storage_key=uuid4().hex, content_type="text/plain", file_size=4,
                    deleted_at=datetime.now(timezone.utc).replace(tzinfo=None)))
            db.commit()
        except Exception:
            db.rollback()
            # A commit response may be lost. Retain any newly written sample files for inspection.
            # Never delete files that may have an already committed metadata row.
            raise
        # Files and metadata already committed. Logical deletion preserves the archived binary.
        delete_ticket(db, t2.id, admin)
    print("测试样本已准备：有效工单、归档工单、两份附件及一条已删除附件元数据。")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    fixture = sub.add_parser("prepare-drill")
    fixture.add_argument("--attachments", type=Path, required=True)
    fixture.add_argument("--confirm", action="store_true", required=True)
    create = sub.add_parser("backup")
    create.add_argument("--expect-database", required=True)
    create.add_argument("--attachments", type=Path)
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--mysql-bin", type=Path)
    create.add_argument("--confirm-quiesced", action="store_true", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("--bundle", type=Path, required=True)
    recover = sub.add_parser("restore")
    recover.add_argument("--expect-database", required=True)
    recover.add_argument("--bundle", type=Path, required=True)
    recover.add_argument("--attachments", type=Path, required=True)
    recover.add_argument("--mysql-bin", type=Path)
    recover.add_argument("--confirm-empty-target", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == "verify":
            result = verify_bundle(args.bundle)
        else:
            # Offline verification does not load the application's .env or connect to MySQL.
            from app.core.config import settings
            from app.db.session import engine
            from app.services.file_storage_service import STORAGE_DIR, DEFAULT_STORAGE_DIR
            protected = [DEFAULT_STORAGE_DIR, STORAGE_DIR]
            project_root = Path(__file__).resolve().parents[2]
            # New backups, drill samples, and restored files must not accidentally enter Git.
            destination = args.output if args.action == "backup" else args.attachments
            if _path(destination).is_relative_to(project_root):
                raise BackupError("备份及演练文件请保存到项目目录之外，避免提交私有数据。")
            if args.action in ("prepare-drill", "restore"):
                if os.environ.get("FLOWDESK_RUN_BACKUP_DRILL") != "1" or settings.smtp_enabled or settings.ai_enabled:
                    raise BackupError("演练必须显式设置 FLOWDESK_RUN_BACKUP_DRILL=1，关闭 SMTP/AI。")
            if args.action == "prepare-drill":
                prepare_drill(engine, settings, args.attachments, protected)
                return 0
            if settings.mysql_database != args.expect_database:
                raise BackupError("配置数据库与 --expect-database 不一致。")
            if args.action == "backup":
                source = args.attachments or STORAGE_DIR
                if settings.mysql_database == DRILL_SOURCE:
                    for path in protected:
                        separate_paths(_path(source), path)
                elif _path(source) != STORAGE_DIR.resolve():
                    raise BackupError("正常备份须使用配置中的附件目录。")
                for path in protected:
                    separate_paths(_path(args.output), path)
                result = backup(engine, settings, source, args.output, args.mysql_bin)
            else:
                result = restore(engine, settings, args.bundle, args.attachments, protected, args.mysql_bin)
        print(f"[通过] {args.action}：{len(result.tables)} 张表，"
              f"{sum(t.rows for t in result.tables.values())} 行，{len(result.files)} 份附件文件，"
              f"{len(result.orphan_files)} 份孤儿文件（保留未删除）。")
        print(f"源库：{result.source_database}；备份 UTC 时间：{result.created_utc}")
        if args.action == "restore":
            print(f"恢复库：{settings.mysql_database}；表结构、数据行哈希和附件校验全部吻合。")
        if args.action == "verify":
            print("仅完成离线哈希检查，不等于真实恢复。")
        return 0
    except (BackupError, OSError, SQLAlchemyError, subprocess.CalledProcessError, ValueError, TypeError) as exc:
        # Do not print SQLAlchemy messages/parameters, CLI arguments or passwords.
        print(f"[未完成] {exc if isinstance(exc, BackupError) else type(exc).__name__}。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
