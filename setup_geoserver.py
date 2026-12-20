"""
KhushkSali - Phase 5: configure GeoServer automatically (REST API).

Creates the workspace, the PostGIS store, publishes the time-enabled drought
layer and the district boundaries, uploads the style, and tests the map.

Needs: GeoServer running (bin/startup.bat) and these lines in your .env file:
    GEOSERVER_URL=http://localhost:8080/geoserver
    GEOSERVER_USER=admin
    GEOSERVER_PASSWORD=your_new_admin_password
    GEOSERVER_DB_PASSWORD=change_me        (password of geoserver_ro from views.sql)

Uses only the Python standard library - nothing to install.
Safe to run again: things that already exist are skipped.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

# ------------------------------------------------------------------ settings
WORKSPACE = "droughtproject"
NAMESPACE_URI = "http://droughtproject.pk"
STORE = "drought_db"
STYLE = "drought_class"
SLD_FILE = "drought_class.sld"


def read_env(path=".env"):
    env = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


env = read_env()
GS = env.get("GEOSERVER_URL", "http://localhost:8080/geoserver").rstrip("/")
USER = env.get("GEOSERVER_USER",)
PASSWORD = env.get("GEOSERVER_PASSWORD",)
DB_PASSWORD = env.get("GEOSERVER_DB_PASSWORD")
if not DB_PASSWORD:
    sys.exit("Set GEOSERVER_DB_PASSWORD in .env (password of geoserver_ro)")
AUTH = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


# ------------------------------------------------------------------ helpers
def call(method, path, body=None, content_type="application/json", ok_exists=True):
    data = None
    if body is not None:
        data = json.dumps(body).encode() if isinstance(body, dict) else body.encode()
    req = urllib.request.Request(GS + path, data=data, method=method)
    req.add_header("Authorization", AUTH)
    if data is not None:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")
        if e.code == 401:
            sys.exit("Login failed: check GEOSERVER_USER / GEOSERVER_PASSWORD in .env")
        if ok_exists and (e.code == 409 or "already exists" in msg.lower()):
            return 409, b"exists"
        sys.exit(f"ERROR {e.code} on {method} {path}\n{msg[:800]}")
    except urllib.error.URLError as e:
        sys.exit(f"Cannot reach GeoServer at {GS} - is startup.bat running?\n{e}")


def step(label, result):
    status = "already exists, skipped" if result[0] == 409 else "done"
    print(f"  {label}: {status}")


# ------------------------------------------------------------------ 1. workspace
print("1. Workspace")
step(WORKSPACE, call("POST", "/rest/namespaces",
                     {"namespace": {"prefix": WORKSPACE, "uri": NAMESPACE_URI}}))

# ------------------------------------------------------------------ 2. PostGIS store
print("2. PostGIS store")
params = {
    "host": "localhost", "port": "5432", "database": "drought", "schema": "public",
    "user": "geoserver_ro", "passwd": DB_PASSWORD, "dbtype": "postgis",
    "Expose primary keys": "true", "Loose bbox": "true",
}
step(STORE, call("POST", f"/rest/workspaces/{WORKSPACE}/datastores", {
    "dataStore": {"name": STORE, "connectionParameters": {
        "entry": [{"@key": k, "$": v} for k, v in params.items()]}}}))

# ------------------------------------------------------------------ 3. layers
print("3. Layers")
ft_path = f"/rest/workspaces/{WORKSPACE}/datastores/{STORE}/featuretypes"

step("v_drought_map (time-enabled)", call("POST", ft_path, {"featureType": {
    "name": "v_drought_map", "nativeName": "v_drought_map",
    "title": "KhushkSali - drought class by month",
    "abstract": "Monthly district drought score (0-100) for Pakistan, 2001-2025. "
                "Score = 40% SPI-3 + 35% VHI + 25% ERA5-Land soil moisture anomaly.",
    "srs": "EPSG:4326",
    "metadata": {"entry": [{"@key": "time", "dimensionInfo": {
        "enabled": True, "attribute": "month", "presentation": "LIST",
        "units": "ISO8601", "defaultValue": {"strategy": "MAXIMUM"}}}]},
}}))

step("districts", call("POST", ft_path, {"featureType": {
    "name": "districts", "nativeName": "districts",
    "title": "KhushkSali - district boundaries (OCHA)", "srs": "EPSG:4326"}}))

# ------------------------------------------------------------------ 4. style
print("4. Style")
if not os.path.exists(SLD_FILE):
    sys.exit(f"{SLD_FILE} not found - put it next to this script")
sld = open(SLD_FILE, encoding="utf-8").read()
r = call("POST", f"/rest/workspaces/{WORKSPACE}/styles?name={STYLE}", sld,
         content_type="application/vnd.ogc.sld+xml")
if r[0] == 409:   # update it so changes to the .sld file are applied
    call("PUT", f"/rest/workspaces/{WORKSPACE}/styles/{STYLE}", sld,
         content_type="application/vnd.ogc.sld+xml", ok_exists=False)
step(STYLE, (201,))

call("PUT", f"/rest/layers/{WORKSPACE}:v_drought_map", {"layer": {
    "defaultStyle": {"name": STYLE, "workspace": WORKSPACE}}}, ok_exists=False)
print("  default style set on v_drought_map")

# ------------------------------------------------------------------ 5. test
print("5. Test")
for month in ["2019-06-01", "2022-08-01"]:
    url = (f"{GS}/{WORKSPACE}/wms?service=WMS&version=1.1.1&request=GetMap"
           f"&layers={WORKSPACE}:v_drought_map&bbox=60.5,23.5,78,37.2"
           f"&width=800&height=650&srs=EPSG:4326&format=image/png&TIME={month}")
    with urllib.request.urlopen(url, timeout=120) as resp:
        img = resp.read()
        if resp.headers.get_content_type() != "image/png":
            sys.exit(f"Map test failed for {month}:\n{img[:800].decode(errors='replace')}")
    name = f"test_map_{month[:7]}.png"
    open(name, "wb").write(img)
    print(f"  saved {name}  ({len(img) // 1024} KB)")

caps = urllib.request.urlopen(
    f"{GS}/{WORKSPACE}/wms?service=WMS&version=1.3.0&request=GetCapabilities", timeout=60
).read().decode(errors="replace")
print("  time dimension in GetCapabilities:", "yes" if 'name="time"' in caps else "NO - check Dimensions tab")

print(f"\nDone. Layer preview: {GS}/web/ -> Layer Preview -> {WORKSPACE}:v_drought_map")
print("Open test_map_2019-06.png and test_map_2022-08.png - they should look different.")