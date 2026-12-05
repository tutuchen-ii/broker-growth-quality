"""把 data/ 下所有 parquet 注册成 DuckDB 视图，方便直接写 SQL。

    from src.db import q, run_sql_file
    q("select channel_code, count(*) from dim_user group by 1")
    run_sql_file("sql/02_channel_funnel.sql")
"""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

con = duckdb.connect()
for f in sorted(DATA.glob("*.parquet")):
    con.execute(f"create or replace view {f.stem} as select * from read_parquet('{f.as_posix()}')")


def q(sql: str):
    """执行 SQL，返回 pandas DataFrame"""
    return con.sql(sql).df()


def run_sql_file(path: str):
    """执行 .sql 文件（以最后一条语句的结果返回）"""
    stmts = [s for s in (ROOT / path).read_text(encoding="utf-8").split(";") if s.strip()]
    for s in stmts[:-1]:
        con.execute(s)
    return q(stmts[-1])
