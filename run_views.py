"""
KhushkSali - prepare the database for GeoServer (runs views.sql for you).

Click Run in VS Code. Uses the DATABASE_URL in your .env file,
the same one load_data.py uses.
"""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()
engine = create_engine(os.environ["DATABASE_URL"])

sql = open("views.sql", encoding="utf-8").read()
setup_part = sql.split("-- 4. checks")[0]          # everything except the check queries

with engine.begin() as c:
    c.exec_driver_sql(setup_part)
print("views.sql applied: geom_web filled, v_drought_map created, geoserver_ro user ready.\n")

with engine.connect() as c:
    print("districts:", c.execute(text("SELECT count(*) FROM districts")).scalar())
    print("invalid geometries:",
          c.execute(text("SELECT count(*) FROM districts WHERE NOT ST_IsValid(geom)")).scalar())
    print("empty web geometries:",
          c.execute(text("SELECT count(*) FROM districts WHERE geom_web IS NULL")).scalar())
    print("rows in v_drought_map:",
          c.execute(text("SELECT count(*) FROM v_drought_map")).scalar())
    print("\ndrought classes:")
    for cls, n in c.execute(text(
            "SELECT drought_class, count(*) FROM drought_status GROUP BY 1 ORDER BY 2 DESC")):
        print(f"  {cls:<12} {n}")
