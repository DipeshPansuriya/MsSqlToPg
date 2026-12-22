"""Behaviour that sqlglot 30.39 changed underneath the converter."""

import pytest

from core import insights, orchestrator, schema_hints
from engines import sqlglot_engine


def flat(sql):
    return " ".join(sql.split())


def codes(result):
    return {w.code for w in result.warnings}


@pytest.mark.parametrize("call", [
    "CONVERT(INT, a)",
    "CONVERT(VARCHAR(10), d, 103)",
    "TRY_CONVERT(INT, a)",
])
def test_convert_is_not_reported_as_dropped(call):
    r = sqlglot_engine.convert(f"SELECT {call} AS x FROM t")
    assert "SG-UNSUPPORTED" not in codes(r)
    assert "CAST(" in r.sql and "TRY_CAST" not in r.sql


def test_multi_table_drop_qualifies_every_temp_table():
    r = sqlglot_engine.convert("DROP TABLE #a, #b")
    assert flat(r.sql) == "DROP TABLE IF EXISTS pg_temp.a, pg_temp.b;"


def test_mixed_drop_does_not_make_the_permanent_table_optional():
    r = sqlglot_engine.convert("DROP TABLE x, #b")
    assert flat(r.sql) == "DROP TABLE x, pg_temp.b;"


def test_bare_expression_statement_is_refused():
    r = sqlglot_engine.convert("INSERT INTO t (a) VALUES (1); RETURNING a")
    assert not r.is_usable
    assert "RETURNING AS" not in r.sql


@pytest.mark.parametrize("amount,added", [
    ("1", "d.DueOn + INTERVAL '1 DAY'"),
    ("d.Grace", "d.DueOn + (INTERVAL '1 DAY' * d.Grace)"),
])
def test_date_column_plus_interval_stays_a_date_inside_parentheses(
        tmp_path, monkeypatch, amount, added):
    path = tmp_path / "column_types.txt"
    path.write_text("docs.dueon\tdate\n", encoding="utf-8")
    monkeypatch.setenv(schema_hints.TYPES_ENV_VAR, str(path))
    schema_hints.reset()
    r = orchestrator.convert(
        f"SELECT d.Id FROM Docs d WHERE d.Cutoff >= DATEADD(day, {amount}, d.DueOn)")
    out = flat(r.sql).replace("( ", "(").replace(" )", ")")
    assert f"CAST({added} AS DATE)" in out
    assert r.validation is not None and r.validation.valid


@pytest.mark.parametrize("where", [
    "DATEADD(MINUTE, @Hold, d.HeldAt) <= @Now",
    "@Now >= DATEADD(MINUTE, @Hold, d.HeldAt)",
])
def test_param_compared_with_a_parenthesised_date_add_is_cast(tmp_path, monkeypatch, where):
    path = tmp_path / "column_types.txt"
    path.write_text("docs.heldat\ttimestamp without time zone\n", encoding="utf-8")
    monkeypatch.setenv(schema_hints.TYPES_ENV_VAR, str(path))
    schema_hints.reset()
    r = orchestrator.convert(f"SELECT d.Id FROM Docs d WHERE {where}")
    assert "CAST(NULLIF(TRIM(CAST(@Now AS TEXT)), '') AS TIMESTAMP)" in flat(r.sql)
    assert r.validation is not None and r.validation.valid


def test_dapper_parameter_survives_being_read_back():
    text = insights.describe("SELECT a FROM t WHERE b = @LocId")
    assert "ABS" not in text.upper()
