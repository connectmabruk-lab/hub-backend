from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.routes.earnings import _chart_group_expression, _chart_label


def test_chart_grouping_compiles_to_postgresql_functions():
    hourly_sql = str(
        select(_chart_group_expression(True)).compile(dialect=postgresql.dialect())
    )
    daily_sql = str(
        select(_chart_group_expression(False)).compile(dialect=postgresql.dialect())
    )

    assert "EXTRACT(hour FROM earnings.created_at)" in hourly_sql
    assert "date(earnings.created_at)" in daily_sql
    assert "strftime" not in hourly_sql + daily_sql


def test_chart_labels_are_consistent():
    assert _chart_label(7, hourly=True) == "07:00"
    assert _chart_label("2026-12-28", hourly=False) == "2026-12-28"
