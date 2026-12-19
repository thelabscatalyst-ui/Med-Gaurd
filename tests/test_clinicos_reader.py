"""medguard_reader: MedGuard's read-only login on the ClinicOS database (contract C1).

These tests build a ClinicOS-SHAPED database (tests/fixtures/clinicos_schema.sql: structure
only, never real data), run contract/clinicos_reader.sql on it exactly as the ClinicOS owner
would, then LOG IN as medguard_reader with a throwaway password and try to break the rules.

Logging in as the role itself, rather than `SET ROLE` from the admin as the M1 tests do,
means role switching and the connection limit are tested faithfully too (docs/FAILURES.md
2026-11-26, "A test that could never fail in production").
"""

import secrets
import time
from contextlib import ExitStack
from pathlib import Path

import psycopg
import pytest
from psycopg import errors, sql

from app.contract.clinicos import CONTRACT_VERSION, READ_COLUMNS, READER_ROLE
from tests import pg

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "tests" / "fixtures" / "clinicos_schema.sql").read_text()
READER_SQL = (ROOT / "contract" / "clinicos_reader.sql").read_text()

# One small row per kind, including fake secrets, so "refused" is meaningful.
SEED_SQL = """
INSERT INTO clinics (id, name, city, plan_type, created_at) VALUES (1, 'Test Clinic', 'Ludhiana', 'clinic', now());
INSERT INTO doctors (id, name, email, phone, password_hash, pin_hash, created_at)
     VALUES (10, 'Dr Test', 'dr@example.test', '9000000000', 'fake-password-hash', 'fake-pin-hash', now());
INSERT INTO clinic_doctors (clinic_id, doctor_id, role, is_active, joined_at) VALUES (1, 10, 'owner', true, now());
INSERT INTO patients (id, doctor_id, clinic_id, name, phone, age, notes, created_at)
     VALUES (100, 10, 1, 'Test Patient', '9111111111', 40, 'private note', now());
INSERT INTO visits (id, doctor_id, patient_id, clinic_id, visit_date, token_number, status)
     VALUES (1000, 10, 100, 1, current_date, 1, 'done');
INSERT INTO bills (id, visit_id, doctor_id, clinic_id, patient_id, total, notes)
     VALUES (5000, 1000, 10, 1, 100, 500, 'private');
INSERT INTO feedback (doctor_id, patient_id, bill_id, token, rating) VALUES (10, 100, 5000, 'secret-link-token', 5);
INSERT INTO password_resets (doctor_id, token_hash, expires_at) VALUES (10, 'fake-reset-hash', now());
"""

# The worst things to leak, named so a failure says exactly what went wrong. The generic
# test below covers every other column outside the contract.
SECRET_COLUMNS = [
    ("doctors", "password_hash"),
    ("doctors", "pin_hash"),
    ("doctors", "email"),
    ("feedback", "token"),  # the patient's public feedback link
    ("patients", "notes"),
    ("appointments", "doctor_notes"),
    ("prescriptions", "advice"),
]

TABLES_OUTSIDE_CONTRACT = [
    "password_resets",
    "email_verifications",
    "clinic_doctor_invites",
    "patient_notes",
    "patient_documents",
    "subscriptions",
    "notifications_log",
]

WRITE_ATTEMPTS = {
    "insert": "INSERT INTO public.patients (doctor_id, name, phone) VALUES (10, 'x', '1')",
    "update": "UPDATE public.patients SET age = 1",
    "delete": "DELETE FROM public.visits",
    "truncate": "TRUNCATE public.bills",
    "drop_table": "DROP TABLE public.feedback",
    "alter_table": "ALTER TABLE public.doctors ADD COLUMN medguard_was_here integer",
    "create_table": "CREATE TABLE public.medguard_was_here (id integer)",
    "create_schema": "CREATE SCHEMA medguard_was_here",
    "create_function": "CREATE FUNCTION public.medguard_fn() RETURNS int LANGUAGE sql AS 'SELECT 1'",
    "advance_sequence": "SELECT nextval('public.patients_id_seq')",
    "create_role": "CREATE ROLE medguard_was_here",
    "become_the_admin": "SET ROLE medguard",
    "raise_own_connection_limit": "ALTER ROLE medguard_reader CONNECTION LIMIT 100",
    "read_server_file": "SELECT pg_read_file('/etc/passwd')",
    "copy_to_program": "COPY (SELECT 1) TO PROGRAM 'id'",
}


def _load_clinicos_schema(name: str) -> str:
    url = pg.recreate_database(name)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(SCHEMA_SQL)
    return url


def _run_reader_script(url: str) -> None:
    # autocommit: the script manages its own BEGIN … COMMIT, like psql does.
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(READER_SQL)


def _granted_columns(url: str) -> set[tuple[str, str, str]]:
    with psycopg.connect(url) as conn:
        return set(
            conn.execute(
                """
                SELECT table_name, column_name, privilege_type
                FROM information_schema.column_privileges
                WHERE grantee = %s AND table_schema = 'public'
                """,
                (READER_ROLE,),
            ).fetchall()
        )


def _wait_until_no_reader_sessions(url: str, timeout_s: float = 3.0) -> None:
    """A closed connection's server process can take a moment to exit, and until it does it
    still counts toward the role's connection limit. Wait, so the limit test isn't flaky."""
    deadline = time.monotonic() + timeout_s
    with psycopg.connect(url, autocommit=True) as admin:
        while time.monotonic() < deadline:
            sessions = admin.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE usename = %s", (READER_ROLE,)
            ).fetchone()[0]
            if sessions == 0:
                return
            time.sleep(0.05)
    raise AssertionError(f"{sessions} {READER_ROLE} session(s) still open")


def _select(table: str, *columns: str) -> sql.Composed:
    return sql.SQL("SELECT {} FROM public.{}").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table)
    )


@pytest.fixture(scope="module")
def clinicos_db():
    """A seeded ClinicOS-shaped database with the reader script applied and a throwaway password."""
    url = _load_clinicos_schema("clinicos_contract_test")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(SEED_SQL)
    _run_reader_script(url)

    password = secrets.token_urlsafe(24)  # random per run, never written anywhere
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(READER_ROLE), sql.Literal(password)
            )
        )
    yield url, password
    # Roles are cluster-wide: leave the local one unable to log in.
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            sql.SQL("ALTER ROLE {} NOLOGIN PASSWORD NULL").format(sql.Identifier(READER_ROLE))
        )


@pytest.fixture(scope="module")
def reader(clinicos_db):
    """Open a connection AS medguard_reader (a real login, not SET ROLE)."""
    url, password = clinicos_db

    def connect(**kwargs) -> psycopg.Connection:
        return psycopg.connect(url, user=READER_ROLE, password=password, **kwargs)

    return connect


@pytest.fixture
def fresh_clinicos_db() -> str:
    """An empty ClinicOS-shaped database, for tests that tamper with it before the script runs."""
    return _load_clinicos_schema("clinicos_contract_drift_test")


# ── What the reader CAN do ─────────────────────────────────────────────────────


@pytest.mark.parametrize("table", READ_COLUMNS)
def test_reader_can_select_every_contract_column(reader, table):
    with reader() as conn:
        conn.execute(_select(table, *READ_COLUMNS[table])).fetchall()


def test_reader_sees_real_rows(reader):
    with reader() as conn:
        assert conn.execute("SELECT id, name FROM public.doctors").fetchall() == [(10, "Dr Test")]
        assert conn.execute("SELECT rating FROM public.feedback").fetchall() == [(5,)]


def test_granted_columns_match_the_contract_exactly(clinicos_db):
    url, _ = clinicos_db
    expected = {(t, c, "SELECT") for t, cols in READ_COLUMNS.items() for c in cols}
    assert _granted_columns(url) == expected


# ── What the reader CANNOT do ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("table", "column"), SECRET_COLUMNS, ids=[f"{t}.{c}" for t, c in SECRET_COLUMNS]
)
def test_secret_columns_are_refused(reader, table, column):
    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute(_select(table, column))


def test_every_column_outside_the_contract_is_refused(clinicos_db, reader):
    url, _ = clinicos_db
    with psycopg.connect(url) as admin:
        all_columns = admin.execute(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
        ).fetchall()
    outside = [(t, c) for t, c in all_columns if c not in READ_COLUMNS.get(t, ())]
    assert len(outside) > 100, "the schema fixture should hold many columns outside the contract"

    readable = []
    with reader(autocommit=True) as conn:  # autocommit: one refusal doesn't abort the rest
        for table, column in outside:
            try:
                conn.execute(_select(table, column) + sql.SQL(" LIMIT 0"))
                readable.append(f"{table}.{column}")
            except errors.InsufficientPrivilege:
                pass
    assert readable == []


def test_select_star_is_refused(reader):
    # Column grants make SELECT * fail, so MedGuard must name every column it reads.
    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SELECT * FROM public.doctors")


@pytest.mark.parametrize("table", TABLES_OUTSIDE_CONTRACT)
def test_tables_outside_the_contract_are_refused(reader, table):
    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute(sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table)))


@pytest.mark.parametrize("statement", WRITE_ATTEMPTS.values(), ids=WRITE_ATTEMPTS.keys())
def test_reader_cannot_write_or_escalate(reader, statement):
    with reader(autocommit=True) as conn:
        # Switch the read-only default OFF first: this proves the privileges refuse the
        # attempt on their own, not just the safety belt.
        conn.execute("SET default_transaction_read_only = off")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(statement)


def test_connection_limit_is_two(clinicos_db, reader):
    _wait_until_no_reader_sessions(clinicos_db[0])
    with ExitStack() as stack:
        stack.enter_context(reader())
        stack.enter_context(reader())
        with pytest.raises(psycopg.OperationalError, match="too many connections"):
            reader()


# ── How the role is set up ─────────────────────────────────────────────────────


def test_sessions_start_read_only_with_timeouts(reader):
    with reader() as conn:
        settings = {
            name: conn.execute("SELECT current_setting(%s)", (name,)).fetchone()[0]
            for name in (
                "transaction_read_only",
                "statement_timeout",
                "idle_in_transaction_session_timeout",
                "lock_timeout",
            )
        }
    assert settings == {
        "transaction_read_only": "on",
        "statement_timeout": "30s",
        "idle_in_transaction_session_timeout": "30s",
        "lock_timeout": "2s",
    }


def test_role_has_no_special_powers_and_belongs_to_no_role(clinicos_db):
    url, _ = clinicos_db
    with psycopg.connect(url) as conn:
        attrs = conn.execute(
            """
            SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
                   rolinherit, rolconnlimit
            FROM pg_roles WHERE rolname = %s
            """,
            (READER_ROLE,),
        ).fetchone()
        memberships = conn.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member = %s::regrole", (READER_ROLE,)
        ).fetchone()[0]
    assert attrs == (False, False, False, False, False, False, 2)
    assert memberships == 0


def test_role_records_the_contract_version(clinicos_db):
    url, _ = clinicos_db
    with psycopg.connect(url) as conn:
        comment = conn.execute(
            "SELECT shobj_description(%s::regrole, 'pg_authid')", (READER_ROLE,)
        ).fetchone()[0]
    assert comment.startswith(f"MedGuard contract v{CONTRACT_VERSION}:")


# ── The script itself ──────────────────────────────────────────────────────────


def test_rerunning_the_script_removes_grants_added_by_hand(clinicos_db, reader):
    url, _ = clinicos_db
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute("GRANT SELECT ON public.doctors TO medguard_reader")
        admin.execute("GRANT INSERT ON public.visits TO medguard_reader")
    with reader() as conn:  # the widening really worked, so the next step proves something
        conn.execute("SELECT password_hash FROM public.doctors")

    _run_reader_script(url)

    with reader() as conn, pytest.raises(errors.InsufficientPrivilege):
        conn.execute("SELECT password_hash FROM public.doctors")
    expected = {(t, c, "SELECT") for t, cols in READ_COLUMNS.items() for c in cols}
    assert _granted_columns(url) == expected


def test_rerunning_the_script_restores_defaults_the_role_switched_off_itself(clinicos_db, reader):
    # Postgres lets a role change its OWN session defaults. That's why privileges, not
    # defaults, are the real lock, and why the script must RESET ALL before setting them.
    url, _ = clinicos_db
    with reader(autocommit=True) as conn:
        conn.execute("SET default_transaction_read_only = off")  # this session only, allowed
        conn.execute("ALTER ROLE medguard_reader SET default_transaction_read_only = off")
        # A setting the script never mentions: 1 GB of sort memory per query, on ClinicOS.
        conn.execute("ALTER ROLE medguard_reader SET work_mem = '1GB'")
    with reader() as conn:
        assert conn.execute("SHOW transaction_read_only").fetchone()[0] == "off"
        assert conn.execute("SHOW work_mem").fetchone()[0] == "1GB"

    _run_reader_script(url)

    with psycopg.connect(url) as admin:
        server_default = admin.execute("SHOW work_mem").fetchone()[0]
    with reader() as conn:
        assert conn.execute("SHOW transaction_read_only").fetchone()[0] == "on"
        assert conn.execute("SHOW work_mem").fetchone()[0] == server_default


def test_script_aborts_and_changes_nothing_when_a_contract_column_is_missing(fresh_clinicos_db):
    # ClinicOS renamed or dropped a column MedGuard depends on: fail loudly, grant nothing.
    with psycopg.connect(fresh_clinicos_db, autocommit=True) as conn:
        conn.execute("ALTER TABLE patients DROP COLUMN age")
    with pytest.raises(errors.UndefinedColumn):
        _run_reader_script(fresh_clinicos_db)
    assert _granted_columns(fresh_clinicos_db) == set()


def test_script_aborts_when_every_role_may_create_in_public(fresh_clinicos_db):
    # The Postgres < 15 default. Our self-check must catch it rather than leave a write path.
    with psycopg.connect(fresh_clinicos_db, autocommit=True) as conn:
        conn.execute("GRANT CREATE ON SCHEMA public TO PUBLIC")
    with pytest.raises(errors.RaiseException, match="can CREATE in schema"):
        _run_reader_script(fresh_clinicos_db)
    assert _granted_columns(fresh_clinicos_db) == set()


def test_script_aborts_when_a_table_is_readable_by_everyone(fresh_clinicos_db):
    # A grant to PUBLIC can't be revoked from one role; the self-check must refuse it.
    with psycopg.connect(fresh_clinicos_db, autocommit=True) as conn:
        conn.execute("GRANT SELECT ON public.password_resets TO PUBLIC")
    with pytest.raises(errors.RaiseException, match="public.password_resets"):
        _run_reader_script(fresh_clinicos_db)
    assert _granted_columns(fresh_clinicos_db) == set()
