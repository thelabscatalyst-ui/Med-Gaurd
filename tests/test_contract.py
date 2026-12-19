"""The contract's column list lives in three places. These tests keep them identical.

  app/contract/clinicos.py      the source of truth (the M3 sync will read from it)
  contract/clinicos_reader.sql  what the ClinicOS database actually grants
  docs/INTEGRATION_CONTRACT.md  what humans read and review

No Docker needed. The integration tests (test_clinicos_reader.py) additionally compare the
list with the grants a real database ends up holding.
"""

import re
from pathlib import Path

from app.contract.clinicos import CONTRACT_VERSION, IDENTITY_COLUMNS, READ_COLUMNS

ROOT = Path(__file__).resolve().parents[1]
READER_SQL = (ROOT / "contract" / "clinicos_reader.sql").read_text()
CONTRACT_DOC = (ROOT / "docs" / "INTEGRATION_CONTRACT.md").read_text()

EXPECTED = {table: set(columns) for table, columns in READ_COLUMNS.items()}


def _sql_grants() -> dict[str, set[str]]:
    grants = re.findall(r"GRANT SELECT \(([^)]*)\)\s+ON public\.(\w+)", READER_SQL)
    return {table: {c.strip() for c in columns.split(",")} for columns, table in grants}


def _doc_rows() -> list[tuple[str, str]]:
    """(table, "columns cell") for each row of the doc's contract table."""
    block = CONTRACT_DOC.split("<!-- contract-columns:start -->")[1]
    block = block.split("<!-- contract-columns:end -->")[0]
    return re.findall(r"^\| `(\w+)` \| ([^|]+) \|", block, flags=re.MULTILINE)


def _doc_table() -> dict[str, set[str]]:
    return {table: {c.strip().strip("*") for c in cols.split(",")} for table, cols in _doc_rows()}


def test_sql_script_grants_exactly_the_contract_columns():
    assert _sql_grants() == EXPECTED


def test_doc_lists_exactly_the_contract_columns():
    assert _doc_table() == EXPECTED


def test_identity_columns_are_read_and_marked_bold_in_the_doc():
    for table, column in IDENTITY_COLUMNS:
        assert column in READ_COLUMNS[table]
    bolded = {(t, c) for t, cols in _doc_rows() for c in re.findall(r"\*\*(\w+)\*\*", cols)}
    assert bolded == set(IDENTITY_COLUMNS)


def test_every_place_states_the_same_contract_version():
    assert f"MedGuard contract v{CONTRACT_VERSION}:" in READER_SQL
    assert f"contract v{CONTRACT_VERSION}" in READER_SQL.splitlines()[2]
    assert f"**Version {CONTRACT_VERSION}**" in CONTRACT_DOC


def test_script_never_grants_table_wide_or_write_access():
    # Belt and braces next to the script's own self-checks: only column-level SELECT.
    for statement in re.findall(r"^\s*GRANT [^;]+;", READER_SQL, flags=re.MULTILINE):
        assert statement.strip().startswith(("GRANT SELECT (", "GRANT USAGE ON SCHEMA public")), (
            statement
        )
