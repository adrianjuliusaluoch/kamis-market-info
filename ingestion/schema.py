"""The lake's tables. `prices` is raw: every value is the text the site shows in its table, nothing parsed or fixed.
The two columns the site does not show are product_id (the product we asked for) and loaded_at (when we saved the row).

    prices   one row per table row on the site, added when first seen. Insert-only, never changed.
    log      one row per product per run
"""

table = "prices"

# the table headings on the site -> our column names
headers = {
    "Commodity": "commodity", "Classification": "classification", "Grade": "grade", "Sex": "sex",
    "Market": "market", "Wholesale": "wholesale", "Retail": "retail", "Supply Volume": "supply_volume",
    "County": "county", "Date": "date",
}
site_columns = list(headers.values())

columns = {"product_id": "INTEGER", **{c: "VARCHAR" for c in site_columns}, "loaded_at": "TIMESTAMP"}

tables = {
    table: columns,
    "log": {"started_at": "TIMESTAMP", "product_id": "INTEGER", "cutoff": "VARCHAR", "pages_read": "INTEGER",
            "rows_read": "INTEGER", "new_rows": "INTEGER", "outcome": "VARCHAR"},
}


def create_table_sql(name):
    cols = ", ".join(f"{c} {kind}" for c, kind in tables[name].items())
    return f"create table if not exists lake.{name} ({cols})"
