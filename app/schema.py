"""Schema bootstrap: Alembic upgrades, legacy migrations, admin seed.

Split out of the app factory so schema concerns are testable and the
composition root stays small. Alembic itself is imported lazily inside the
helpers — importing this module must never trigger a migration run.
"""
import os
import secrets

from sqlalchemy import text
from werkzeug.security import generate_password_hash

from .config import BASE_DIR, LEGACY_ROLE_MAP, log
from .db_models import (Organization, OrganizationMembership, User, db)

BASELINE_REVISION = "9383594ef845"


def _alembic_config():
    from alembic.config import Config
    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))
    return cfg


def _alembic_upgrade():
    from alembic import command
    command.upgrade(_alembic_config(), "head")


def _alembic_stamp(revision):
    from alembic import command
    command.stamp(_alembic_config(), revision)


def _ensure_schema():
    """Versioned schema management via Alembic.

    - Fresh database: `upgrade head` creates everything from migration 0001.
    - Pre-existing database without alembic_version: apply the legacy ad-hoc
      migrations (idempotent column adds for pre-tenancy schemas), create any
      missing tables, stamp the baseline revision, then upgrade — so only
      genuinely new migrations run. Never drops or recreates data.
    - Managed database: plain `upgrade head`."""
    insp = db.inspect(db.engine)
    tables = set(insp.get_table_names())
    if "alembic_version" in tables:
        db.session.rollback()  # release any incidental txn before DDL
        _alembic_upgrade()
        return
    if tables:
        users_preexisting = "users" in tables
        db.create_all()
        _ensure_model_columns()
        _migrate_schema(users_preexisting)
        # Legacy helpers can leave an open read transaction (e.g. an early
        # return in _migrate_legacy_users); on PostgreSQL that blocks the
        # ALTER TABLEs Alembic is about to run — self-deadlock. Roll back.
        db.session.rollback()
        # Stamp the BASELINE revision (not head) so migrations added after
        # the baseline still run on pre-existing databases.
        _alembic_stamp(BASELINE_REVISION)
        _alembic_upgrade()
        return
    _alembic_upgrade()


def _migrate_schema(users_preexisting):
    """Add tenancy columns to pre-existing tables and backfill NULL org ids."""
    insp = db.inspect(db.engine)
    with db.engine.begin() as conn:
        hcols = {c["name"] for c in insp.get_columns("history")}
        if "organization_id" not in hcols:
            conn.exec_driver_sql(
                "ALTER TABLE history ADD COLUMN organization_id INTEGER "
                "REFERENCES organizations(id)")
        bcols = {c["name"] for c in insp.get_columns("bulk_jobs")}
        if "organization_id" not in bcols:
            conn.exec_driver_sql(
                "ALTER TABLE bulk_jobs ADD COLUMN organization_id INTEGER "
                "REFERENCES organizations(id)")
        if "created_by" not in bcols:
            conn.exec_driver_sql("ALTER TABLE bulk_jobs ADD COLUMN created_by INTEGER")
        if "token_hash" not in bcols:
            conn.exec_driver_sql("ALTER TABLE bulk_jobs ADD COLUMN token_hash VARCHAR(64)")
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_bulk_jobs_token_hash ON bulk_jobs (token_hash)")
        if "expires_at" not in bcols:
            exp_type = (db.metadata.tables["bulk_jobs"].c["expires_at"].type
                        .compile(dialect=db.engine.dialect))
            conn.exec_driver_sql(
                f"ALTER TABLE bulk_jobs ADD COLUMN expires_at {exp_type}")
    # Backfill rows that predate tenancy into the default organization.
    default_org = _default_org()
    if default_org is not None:
        with db.engine.begin() as conn:
            conn.execute(text("UPDATE history SET organization_id = :o WHERE organization_id IS NULL"),
                         {"o": default_org.id})
            conn.execute(text("UPDATE bulk_jobs SET organization_id = :o WHERE organization_id IS NULL"),
                         {"o": default_org.id})
    if users_preexisting:
        _migrate_legacy_users()


def _default_org():
    name = os.environ.get("ESPS_DEFAULT_ORG_NAME", "Default Organization").strip() or "Default Organization"
    org = Organization.query.filter_by(name=name).first()
    if org is None:
        org = Organization(name=name)
        db.session.add(org)
        db.session.commit()
    return org


# Columns renamed after the initial release. The legacy ensure-path must RENAME
# (preserving data) rather than ADD an empty column when the old name exists.
COLUMN_RENAMES = {("rate_limits", "window"): "window_end"}


def _ensure_model_columns():
    """Legacy-path helper: add columns present in the models but missing from
    pre-existing tables (create_all never alters existing tables). Added
    columns are nullable; unique columns get a matching unique index.
    Backfills users.is_active so migrated accounts stay usable."""
    insp = db.inspect(db.engine)
    existing_tables = set(insp.get_table_names())
    cols_by_table = {t: {c["name"] for c in insp.get_columns(t)}
                     for t in existing_tables}
    dialect = db.engine.dialect
    added = []
    with db.engine.begin() as conn:
        for table in db.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = cols_by_table[table.name]
            for col in table.columns:
                if col.name in have:
                    continue
                # Renamed column? Move the old one instead of adding an empty
                # duplicate (data preserved; old index follows the column).
                old = next((o for (t, o), n in COLUMN_RENAMES.items()
                            if t == table.name and n == col.name and o in have),
                           None)
                if old:
                    conn.exec_driver_sql(
                        f'ALTER TABLE "{table.name}" RENAME COLUMN '
                        f'"{old}" TO "{col.name}"')
                    added.append(f"{table.name}.{old}->{col.name}")
                    have.add(col.name)
                    continue
                coltype = col.type.compile(dialect=dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE "{table.name}" ADD COLUMN '
                    f'"{col.name}" {coltype}')
                added.append(f"{table.name}.{col.name}")
                if col.unique:
                    conn.exec_driver_sql(
                        f'CREATE UNIQUE INDEX IF NOT EXISTS '
                        f'"ix_{table.name}_{col.name}" '
                        f'ON "{table.name}" ("{col.name}")')
        if "users" in existing_tables and "is_active" in cols_by_table["users"]:
            # Bind a real boolean — literal 1 fails on PostgreSQL boolean cols.
            conn.execute(text(
                "UPDATE users SET is_active = :t WHERE is_active IS NULL"),
                {"t": True})
    if added:
        log.info("Added missing columns to legacy schema: %s", added)


def _migrate_legacy_users():
    """If a pre-auth `users` table with a flat `role` column exists, map each
    user into the default organization. Best-effort; new installs skip this."""
    try:
        insp = db.inspect(db.engine)
        ucols = {c["name"] for c in insp.get_columns("users")}
        if "role" not in ucols:
            return
        org = _default_org()
        for u in User.query.all():
            legacy = db.session.execute(
                text("SELECT role FROM users WHERE id = :i"), {"i": u.id}).scalar()
            if legacy is None:
                continue
            role = LEGACY_ROLE_MAP.get(str(legacy).upper(), "HR_VIEWER")
            exists = OrganizationMembership.query.filter_by(
                user_id=u.id, organization_id=org.id).first()
            if exists is None:
                db.session.add(OrganizationMembership(
                    user_id=u.id, organization_id=org.id, role=role))
        db.session.commit()
        log.info("Migrated legacy users into organization '%s'", org.name)
    except Exception:
        db.session.rollback()
        log.exception("Legacy user migration failed")


def _seed_admin():
    """Create the initial SUPER_ADMIN + organization from env vars.
    Never hardcodes credentials."""
    org = _default_org()
    if User.query.count() > 0:
        return
    username = os.environ.get("ADMIN_USERNAME", "admin").strip()
    password = os.environ.get("ADMIN_PASSWORD", "")
    if not password:
        if os.environ.get("VERCEL") or os.environ.get("ESPS_ENV", "").lower() == "production":
            # Never emit or persist a generated credential in production.
            log.error("ADMIN_PASSWORD is not set; refusing to seed a default "
                      "admin with a generated password. Set ADMIN_USERNAME and "
                      "ADMIN_PASSWORD before first deploy.")
            return
        password = secrets.token_urlsafe(12)
        log.warning(
            "DEV ONLY: no ADMIN_PASSWORD set; generated one-time admin password "
            "for '%s': %s (set ADMIN_PASSWORD env var in production)",
            username, password,
        )
    user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.flush()
    db.session.add(OrganizationMembership(
        user_id=user.id, organization_id=org.id, role="SUPER_ADMIN"))
    db.session.commit()
    log.info("Seeded initial SUPER_ADMIN '%s' in org '%s'", username, org.name)
