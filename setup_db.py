import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

here = Path(__file__).parent
load_dotenv(here / ".env")
engine = create_engine(os.environ["DATABASE_URL"])

with engine.begin() as c:
    c.execute(text("CREATE EXTENSION IF NOT EXISTS postgis;"))
    c.execute(text((here / "schema.sql").read_text()))
    c.execute(text((here / "indexes.sql").read_text()))
print("PostGIS enabled, tables and indexes created.")
