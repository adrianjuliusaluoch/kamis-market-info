"""The lakehouse: DuckLake with its catalog in Neon and its data files in the Hugging Face bucket.

    python ingestion/lake.py      row counts in the lake
"""
from datetime import datetime, timezone

import duckdb

import config
import schema


def q(text):
    return text.replace("'", "''")


def connect():
    # Open DuckDB with the bucket credentials and attach the lakehouse as `lake`
    con = duckdb.connect()
    for extension in ("ducklake", "postgres", "httpfs"):
        con.execute(f"install {extension}")
        con.execute(f"load {extension}")
    con.execute(f"""
        create or replace secret hf (
            type s3, key_id '{q(config.HF_S3_KEY_ID)}', secret '{q(config.HF_S3_SECRET)}',
            endpoint 's3.hf.co/{q(config.HF_NAMESPACE)}', region 'us-east-1', url_style 'path'
        )
    """)
    # own folder in the bucket and own catalog schema; limit 0 = always write parquet files
    con.execute(f"""
        attach 'ducklake:postgres:{q(config.PG_CATALOG)}' as lake (
            data_path 's3://{q(config.HF_BUCKET)}/{config.LAKE_PREFIX}',
            metadata_schema '{config.CATALOG_SCHEMA}',
            data_inlining_row_limit 0
        )
    """)
    return con


def create_tables(con):
    for name in schema.tables:
        con.execute(schema.create_table_sql(name))


def count(con, name):
    return con.execute(f"select count(*) from {name}").fetchone()[0]


def dates_in_lake(con, product):
    # the date texts we already hold for a product, exactly as the site showed them
    return [r[0] for r in con.execute(
        f"select distinct date from lake.{schema.table} where product_id = {int(product)}").fetchall()]


def raw_path(product, run_time):
    return (f"s3://{config.HF_BUCKET}/{config.RAW_PREFIX}{schema.table}/year={run_time:%Y}/month={run_time:%m}/"
            f"day={run_time:%d}/{schema.table}_{product}_{run_time:%Y%m%d%H%M%S}.parquet")


def save(con, product, rows, log):
    """Add the rows the lake does not have yet. rows = list of {site column: text}; log = the run's log row (a dict).

    A row counts as already there when the lake has an identical row (every column the same) for that product and
    date. If the site shows the same row twice, both are kept: the lake keeps as many copies as the site shows.
    A row the site later changes is a different row, so the changed version is added and the old one stays."""
    run_time = datetime.now(timezone.utc)
    t = schema.table
    cols = schema.site_columns
    key = ", ".join(["product_id"] + cols)

    con.execute(f"create or replace temp table incoming (product_id INTEGER, {', '.join(c + ' VARCHAR' for c in cols)})")
    if rows:
        marks = ", ".join("?" * (len(cols) + 1))
        con.executemany(f"insert into incoming ({key}) values ({marks})",
                        [[product] + [r[c] for c in cols] for r in rows])

    same = " and ".join(f"l.{c} = i.{c}" for c in ["product_id"] + cols)
    loaded = run_time.replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
    con.execute(f"""
        create or replace temp table new_{t} as
        with i as (select *, row_number() over (partition by {key}) as n from incoming),
             l as (select {key}, row_number() over (partition by {key}) as n
                   from lake.{t}
                   where product_id = {int(product)} and date in (select date from incoming))
        select i.* exclude (n), timestamp '{loaded}' as loaded_at
        from i
        where not exists (select 1 from l where l.n = i.n and {same})
    """)

    n = count(con, f"new_{t}")
    if n:                                                       # raw layer first
        con.execute(f"copy (select * from new_{t}) to '{q(raw_path(product, run_time))}' (format parquet)")
    print(f"  raw {t}: {n:,} new rows")

    log = {**log, "new_rows": n}
    log_cols = list(schema.tables["log"])
    con.execute("begin")
    try:
        con.execute(f"insert into lake.{t} by name select * from new_{t}")
        con.execute(f"insert into lake.log ({', '.join(log_cols)}) values ({', '.join('?' * len(log_cols))})",
                    [log.get(c) for c in log_cols])
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise
    return n


if __name__ == "__main__":
    con = connect()
    for name in schema.tables:
        try:
            print(f"{name}: {count(con, 'lake.' + name):,} rows")
        except duckdb.CatalogException:
            print(f"{name}: not created yet")
