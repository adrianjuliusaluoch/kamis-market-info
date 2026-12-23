# Settings and secrets, all read from environment variables (or a .env file locally)
import os
import re

from dotenv import load_dotenv

load_dotenv()

HF_NAMESPACE = os.environ["HF_NAMESPACE"]
HF_BUCKET = os.environ["HF_BUCKET"]
HF_S3_KEY_ID = os.environ["HF_S3_KEY_ID"]
HF_S3_SECRET = os.environ["HF_S3_SECRET"]
PG_CATALOG = os.environ["PG_CATALOG"]

# folder in the bucket and schema in the catalog; use "kamis_test" while testing
lake_name = "kamis"

# derived from lake_name, so every file agrees on the names
CATALOG_SCHEMA = lake_name
LAKE_PREFIX = f"lake/{lake_name}/"
RAW_PREFIX = f"raw/{lake_name}/"

if not re.fullmatch(r"[a-z][a-z0-9_]*", CATALOG_SCHEMA):
    raise SystemExit(f"lake_name {lake_name!r} is not usable as a schema name (lowercase letters, digits, _)")

# the first run (and --full) reads back to this date and no further; older years are not loaded
START_DATE = "2026-01-01"

# the KAMIS products to load: product id -> name (the name is only for messages; the table keeps the id)
PRODUCTS = {
    1: "Dry Maize",
    249: "Maize Flour",
    154: "Kales",
    58: "Cabbages",
    61: "Tomatoes",
    158: "Onions",
    73: "Meat Beef",
    77: "Omena",
    68: "Tilapia",
    72: "Eggs",
    64: "Beans Rosecoco",
    57: "Red Irish potato",
    162: "Cassava Fresh",
    163: "White Irish Potatoes",
    10: "Green Grams",
    226: "Banana",
    150: "Water Melon",
    151: "Pineapples",
    142: "Avocado",
    153: "Milk",
    140: "Cattle",
    167: "Sheep",
    168: "Goat",
    227: "Chicken",
    217: "Fertilizer"
}
