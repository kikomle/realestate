"""Fetch real aerial satellite imagery (Esri World Imagery) and OpenStreetMap 3D
building footprints centered and rotated to Močire Zadar H's exact real-world
GPS coordinates and compass azimuth.

Outputs:
- public/models/mocire-h/zadar_earth_sat.jpg (2048x2048 rotated 1400m x 1400m aerial map)
- assets/geometry/zadar-osm-buildings.json (real surrounding building polygons in Building H local meters)

Run:
  python3 scripts/blender/fetch_earth_context.py
"""
import json
import math
import os
import subprocess
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_SAT = os.path.join(ROOT, "public/models/mocire-h/zadar_earth_sat.jpg")
OUT_OSM = os.path.join(ROOT, "assets/geometry/zadar-osm-buildings.json")
SCRATCH = "/Users/enzokutic/.gemini/antigravity/brain/d37cc965-2734-47d3-89d8-9c634a4bdcb7/scratch"
os.makedirs(os.path.dirname(OUT_SAT), exist_ok=True)
os.makedirs(os.path.dirname(OUT_OSM), exist_ok=True)
os.makedirs(SCRATCH, exist_ok=True)

# Verified pixel-exact GPS center of Building H (local x=32.4135, y=9.43) from z18 Esri imagery:
# - Building H local +Y (SW -> NE, perpendicular to front facade) points along true bearing 050.0° (NE)
# - Building H local +X (NW -> SE, long axis of Building H) points along true bearing 140.0° (SE)
CENTER_LAT = 44.130648
CENTER_LON = 15.226144
H_LOCAL_CX = 32.4135
H_LOCAL_CY = 9.430
AZIMUTH_Y_DEG = 50.0  # Clockwise from True North to Building H local +Y

# Output satellite plane covers 1400m x 1400m centered on Building H center
SAT_SIZE_M = 1400.0
SAT_OUT_PX = 2048

M_PER_DEG_LAT = 111132.0
M_PER_DEG_LON = 111320.0 * math.cos(math.radians(CENTER_LAT))

AZ_RAD = math.radians(AZIMUTH_Y_DEG)
SIN_A = math.sin(AZ_RAD)
COS_A = math.cos(AZ_RAD)


def latlon_to_local(lat: float, lon: float) -> tuple[float, float]:
    """Convert WGS84 (lat, lon) to Building H local meters (x, y)."""
    d_east = (lon - CENTER_LON) * M_PER_DEG_LON
    d_north = (lat - CENTER_LAT) * M_PER_DEG_LAT
    # Local +Y unit vector in (E, N) is (sin A, cos A)
    # Local +X unit vector in (E, N) is (cos A, -sin A)  [90° clockwise from +Y]
    lx = d_east * COS_A - d_north * SIN_A
    ly = d_east * SIN_A + d_north * COS_A
    return (H_LOCAL_CX + lx, H_LOCAL_CY + ly)


def deg2tile_f(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    n = 2 ** zoom
    xt = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(lat)
    yt = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n
    return xt, yt


def fetch_satellite_map():
    """Stitch z17 Esri World Imagery tiles and rotate cleanly to Building H's exact azimuth."""
    z = 17
    tx_f, ty_f = deg2tile_f(CENTER_LAT, CENTER_LON, z)
    cx, cy = int(math.floor(tx_f)), int(math.floor(ty_f))

    # At lat 44.13°, z17 ground resolution is ~0.856 m/px (~219 m per 256px tile).
    # For a rotated 1400m square we need diagonal ~1980m -> radius ~990m -> +/- 5 tiles (11x11).
    rad_tiles = 5
    grid_n = rad_tiles * 2 + 1
    mosaic = Image.new("RGB", (grid_n * 256, grid_n * 256))
    tile_cache = os.path.join(SCRATCH, "esri_z17_cache")
    os.makedirs(tile_cache, exist_ok=True)

    for dx in range(-rad_tiles, rad_tiles + 1):
        for dy in range(-rad_tiles, rad_tiles + 1):
            tx, ty = cx + dx, cy + dy
            tpath = os.path.join(tile_cache, f"{z}_{tx}_{ty}.jpg")
            if not os.path.exists(tpath):
                url = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{ty}/{tx}"
                subprocess.run(
                    ["curl", "-fsSL", "-A", "MocireZadarSelector/1.0", url, "-o", tpath],
                    check=True,
                )
            im = Image.open(tpath).convert("RGB")
            mosaic.paste(im, ((dx + rad_tiles) * 256, (dy + rad_tiles) * 256))

    # Exact pixel position of Building H center inside the unstitched mosaic
    center_px_x = (tx_f - (cx - rad_tiles)) * 256.0
    center_px_y = (ty_f - (cy - rad_tiles)) * 256.0

    # Meters per pixel at this latitude and zoom
    m_per_px = (156543.03392 * math.cos(math.radians(CENTER_LAT))) / (2 ** z)
    crop_half_px = (SAT_SIZE_M * 0.5) / m_per_px

    # Rotate image counter-clockwise by +AZIMUTH_Y_DEG (PIL rotate is CCW!)
    # Wait: True North is UP (-img_y), True East is RIGHT (+img_x).
    # Local +Y is 50° clockwise from North (pointing upper-right).
    # Rotating the image COUNTER-CLOCKWISE by +50° moves bearing 050° straight UP (-img_y)
    # and bearing 140° (+X) straight RIGHT (+img_x)!
    rotated = mosaic.rotate(
        AZIMUTH_Y_DEG,
        resample=Image.Resampling.BICUBIC,
        expand=False,
        center=(center_px_x, center_px_y),
    )

    box = (
        center_px_x - crop_half_px,
        center_px_y - crop_half_px,
        center_px_x + crop_half_px,
        center_px_y + crop_half_px,
    )
    cropped = rotated.crop(box).resize((SAT_OUT_PX, SAT_OUT_PX), Image.Resampling.LANCZOS)
    cropped.save(OUT_SAT, format="JPEG", quality=86, optimize=True)
    kb = os.path.getsize(OUT_SAT) / 1024.0
    print(f"SAT_EXPORT_OK {OUT_SAT} ({SAT_OUT_PX}x{SAT_OUT_PX}, {SAT_SIZE_M:.0f}m, {m_per_px:.3f} m/px, {kb:.1f} KB)")
    return cropped


def polygon_area(pts: list[tuple[float, float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return abs(a) * 0.5


def parse_height_m(tags: dict, area_m2: float) -> tuple[float, str]:
    """Return (wall_height_m, kind) from OSM tags & footprint area."""
    btype = (tags.get("building") or "yes").lower()
    amenity = (tags.get("amenity") or "").lower()
    levels = None
    for k in ("building:levels", "levels"):
        if k in tags:
            try:
                levels = float(str(tags[k]).split(";")[0].strip())
                break
            except ValueError:
                pass
    height = None
    if "height" in tags:
        try:
            height = float(str(tags["height"]).replace("m", "").strip())
        except ValueError:
            pass

    is_institutional = (
        btype in ("school", "public", "commercial", "industrial", "retail", "sports_hall", "warehouse", "civic", "kindergarten")
        or amenity in ("school", "kindergarten", "community_centre")
        or area_m2 > 550.0
    )
    is_apartment = btype in ("apartments", "dormitory") or (levels is not None and levels >= 4)

    if height is not None and 2.5 <= height <= 40.0:
        h = height
    elif levels is not None and 1 <= levels <= 12:
        h = levels * 3.05 + 0.5
    elif is_apartment:
        h = 16.0
    elif is_institutional:
        h = 8.2
    elif area_m2 < 45.0:
        h = 3.4
    elif area_m2 < 120.0:
        h = 6.2
    elif area_m2 < 260.0:
        h = 7.6
    else:
        h = 9.2

    if is_apartment:
        kind = "apartment"
    elif is_institutional:
        kind = "commercial"
    else:
        kind = "house"
    return round(h, 2), kind


def fetch_osm_buildings():
    """Load/fetch OSM building footprints within 550m and transform to Building H local meters."""
    osm_cache = os.path.join(SCRATCH, "osm_mocire.json")
    if not os.path.exists(osm_cache):
        q = f"""[out:json][timeout:30];
(
  way["building"](around:580,{CENTER_LAT},{CENTER_LON});
);
out body;
>;
out skel qt;"""
        out = subprocess.check_output(
            [
                "curl", "-fsSL", "-A", "MocireZadarSelector/1.0",
                "-H", "Accept: application/json",
                "--data-urlencode", "data=" + q,
                "https://overpass-api.de/api/interpreter",
            ],
            timeout=40,
        )
        with open(osm_cache, "wb") as f:
            f.write(out)

    raw = json.load(open(osm_cache, encoding="utf-8"))
    nodes = {e["id"]: (e["lat"], e["lon"]) for e in raw["elements"] if e["type"] == "node"}

    buildings = []
    skipped_site = 0
    for e in raw["elements"]:
        if e["type"] != "way":
            continue
        tags = e.get("tags", {})
        if "building" not in tags:
            continue
        nids = e.get("nodes", [])
        pts = [latlon_to_local(*nodes[nid]) for nid in nids if nid in nodes]
        if len(pts) < 4:
            continue
        # Remove duplicate closing point
        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 0.05:
            pts = pts[:-1]
        if len(pts) < 3:
            continue

        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        dist = math.hypot(cx - H_LOCAL_CX, cy - H_LOCAL_CY)
        if dist > 460.0:
            continue

        # Exclude any OSM footprint overlapping our detailed Building H + J1/J2 hero site
        if -12.0 <= cx <= 76.0 and -98.0 <= cy <= 32.0:
            skipped_site += 1
            continue

        area = polygon_area(pts)
        if area < 14.0:
            continue

        h_m, kind = parse_height_m(tags, area)
        buildings.append({
            "osm_id": e["id"],
            "kind": kind,
            "height_m": h_m,
            "area_m2": round(area, 1),
            "cx": round(cx, 2),
            "cy": round(cy, 2),
            "polygon_m": [[round(p[0], 2), round(p[1], 2)] for p in pts],
        })

    buildings.sort(key=lambda b: math.hypot(b["cx"] - H_LOCAL_CX, b["cy"] - H_LOCAL_CY))
    payload = {
        "schema": "mocire-h.earth-context/1",
        "attribution": "Satellite: Esri World Imagery; Buildings: OpenStreetMap contributors (ODbL)",
        "center_lat": CENTER_LAT,
        "center_lon": CENTER_LON,
        "local_center_m": [H_LOCAL_CX, H_LOCAL_CY],
        "azimuth_y_deg": AZIMUTH_Y_DEG,
        "sat_size_m": SAT_SIZE_M,
        "building_count": len(buildings),
        "buildings": buildings,
    }
    with open(OUT_OSM, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    print(f"OSM_EXPORT_OK {OUT_OSM}: {len(buildings)} buildings kept (skipped {skipped_site} inside hero site)")
    return payload


def write_alignment_proof(sat_img: Image.Image, osm_payload: dict):
    """Draw Building H, J1, J2, and OSM footprints onto a zoomed center crop for visual verification."""
    proof = sat_img.copy()
    draw = ImageDraw.Draw(proof)

    def m2px(x: float, y: float) -> tuple[float, float]:
        u = (x - (H_LOCAL_CX - SAT_SIZE_M * 0.5)) / SAT_SIZE_M
        v = ((H_LOCAL_CY + SAT_SIZE_M * 0.5) - y) / SAT_SIZE_M
        return (u * SAT_OUT_PX, v * SAT_OUT_PX)

    # Draw OSM footprints in cyan/yellow
    for b in osm_payload["buildings"]:
        pts = [m2px(p[0], p[1]) for p in b["polygon_m"]]
        if len(pts) >= 3:
            col = (255, 220, 60) if b["kind"] == "commercial" else (80, 220, 255)
            draw.polygon(pts, outline=col, width=2)

    # Draw Building H (red), J2 (lime), J1 (lime)
    for (x0, y0, x1, y1, col) in (
        (0.0, 0.0, 64.827, 18.86, (255, 50, 50)),
        (1.0, -90.0, 19.0, -36.0, (60, 255, 80)),
        (43.0, -76.0, 61.0, -36.0, (60, 255, 80)),
    ):
        p0 = m2px(x0, y1)
        p1 = m2px(x1, y0)
        draw.rectangle([p0[0], p0[1], p1[0], p1[1]], outline=col, width=3)

    # Crop central 800x800px (~550m x 550m) for crisp visual inspection
    c = SAT_OUT_PX // 2
    crop = proof.crop((c - 420, c - 420, c + 420, c + 420))
    out_proof = os.path.join(SCRATCH, "earth_alignment_proof.jpg")
    crop.save(out_proof, quality=92)
    print(f"PROOF_OK {out_proof}")


def main():
    sat_img = fetch_satellite_map()
    osm_payload = fetch_osm_buildings()
    write_alignment_proof(sat_img, osm_payload)


if __name__ == "__main__":
    main()
