# Maps: real borders from Natural Earth (public domain), via world-atlas countries-50m.json (TopoJSON) in assets/mapas/.
# Decodes the TopoJSON once, keeps the world light (fewer points far from the stops) and the countries we fly to in full detail.
#   world(stops) -> dict ready to embed in the page: {"c": [[id, [ring, ...]], ...], "stops": [...]}
import json
import math
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
import base  # noqa: E402
TOPO = base.ASSETS / "mapas" / "countries-50m.json"
ISO = {"de": "276", "us": "840", "br": "076", "jp": "392", "fr": "250", "gb": "826", "it": "380", "es": "724", "pt": "620", "cn": "156",
       "kr": "410", "ca": "124", "mx": "484", "ar": "032", "in": "356", "ru": "643", "au": "036", "nl": "528", "ch": "756", "at": "040",
       "se": "752", "no": "578", "dk": "208", "pl": "616", "be": "056", "ie": "372", "za": "710", "eg": "818", "tr": "792", "gr": "300", "ua": "804", "by": "112", "fi": "246", "is": "352", "pa": "591", "co": "170", "cr": "188", "ve": "862", "pe": "604", "cl": "152", "np": "524"}


@lru_cache(maxsize=1)
def _topo():
    t = json.loads(TOPO.read_text(encoding="utf-8"))
    sx, sy = t["transform"]["scale"]
    tx, ty = t["transform"]["translate"]
    arcs = []
    for a in t["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in a:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    countries = {}
    for g in t["objects"]["countries"]["geometries"]:
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]] if g["type"] == "Polygon" else []
        rings = []
        for poly in polys:
            for ring in poly:
                pts = []
                for i in ring:
                    seg = arcs[i] if i >= 0 else arcs[~i][::-1]
                    pts.extend(seg if not pts else seg[1:])
                rings.append(pts)
        countries[str(g.get("id", ""))] = {"name": g.get("properties", {}).get("name", ""), "rings": rings}
    return countries


def _thin(ring, step):
    """Drop points closer than `step` degrees to the last kept one (keeps the shape, loses the lace)."""
    out = [ring[0]]
    for p in ring[1:]:
        if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= step:
            out.append(p)
    if len(out) < 4:
        return None
    return out


def _area(r):
    return abs(sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1))) / 2


def main_ring(code):
    rings = _topo()[ISO[code]]["rings"]
    return max(rings, key=_area)


def stop_view(code, frac=.42):
    """Where to look and how big the globe must be so the country's main landmass spans about `frac` of the frame."""
    r = main_ring(code)
    lons, lats = [p[0] for p in r], [p[1] for p in r]
    lon, lat = (min(lons) + max(lons)) / 2, (min(lats) + max(lats)) / 2
    span = max((max(lons) - min(lons)) * math.cos(math.radians(lat)), (max(lats) - min(lats)) * 1.6)
    R = 1920 * frac / max(.02, math.radians(span))
    return round(lon, 3), round(lat, 3), round(min(9000.0, max(420.0, R)), 1)


def world(stops):
    ids = {ISO[c] for c, _ in stops if c in ISO}
    out = []
    for cid, c in _topo().items():
        step = .02 if cid in ids else .35
        rings = []
        for r in c["rings"]:
            t = _thin(r, step)
            if t:
                rings.append([round(v, 2) for p in t for v in p])
        if rings:
            out.append([cid, rings])
    st = []
    for code, name in stops:
        lon, lat, R = stop_view(code)
        mr = main_ring(code)
        st.append({"code": code, "id": ISO[code], "name": name, "lon": lon, "lat": lat, "R": R,
                   "main": [round(v, 3) for p in _thin(mr, .02) for v in p]})
    return {"c": out, "stops": st}


if __name__ == "__main__":
    import time
    t0 = time.time()
    w = world([("de", "ALEMANHA"), ("us", "EUA")])
    n = sum(len(r) // 2 for _, rs in w["c"] for r in rs)
    print(len(w["c"]), "países,", n, "pontos,", len(json.dumps(w)) // 1024, "KB,", f"{time.time() - t0:.1f}s")
    print([(s["code"], s["lon"], s["lat"], s["R"]) for s in w["stops"]])
