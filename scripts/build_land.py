"""Turn Natural Earth's 1:50m land outline into the one SVG path the map draws (site/land.txt).

Run once, by hand:
    npm pack world-atlas@2.0.2 && tar -xzf world-atlas-2.0.2.tgz
    uv run python scripts/build_land.py package/land-50m.json

Units are hundredths of a degree on a Mercator projection: x = longitude, y = -mercator(latitude).
"""

import json
import math
import sys
from itertools import pairwise
from pathlib import Path

TOLERANCE = 3  # hundredths of a degree, about 3 km at the equator: finer than one pixel at full zoom
SOUTH, NORTH = -70.0, 84.0  # Mercator runs to infinity at the poles


def mercator(lon: float, lat: float) -> tuple[float, float]:
    lat = min(max(lat, SOUTH), NORTH)
    return lon * 100, -math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))) * 100


def decode_arcs(topology: dict) -> list[list[tuple[float, float]]]:
    """TopoJSON stores each point as a step from the previous one, in quantized units."""
    (kx, ky), (tx, ty) = topology["transform"]["scale"], topology["transform"]["translate"]
    arcs = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            points.append((x * kx + tx, y * ky + ty))
        arcs.append(points)
    return arcs


def ring(indices: list[int], arcs: list) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for i in indices:
        arc = arcs[i] if i >= 0 else arcs[~i][::-1]
        points += arc if not points else arc[1:]
    return points


def unwrap(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Keep outlines that cross the date line in one piece: longitude runs on past 180 instead of jumping."""
    out = [points[0]]
    for lon, lat in points[1:]:
        out.append((lon - 360 * round((lon - out[-1][0]) / 360), lat))
    return out


def simplify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Douglas-Peucker: drop points closer than TOLERANCE to the line between the ones kept."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        (ax, ay), (bx, by) = points[start], points[end]
        length = math.hypot(bx - ax, by - ay)
        worst, index = 0.0, 0
        for i in range(start + 1, end):
            px, py = points[i]
            if length:
                distance = abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / length
            else:
                distance = math.hypot(px - ax, py - ay)
            if distance > worst:
                worst, index = distance, i
        if worst > TOLERANCE:
            keep.add(index)
            stack += [(start, index), (index, end)]
    return [points[i] for i in sorted(keep)]


def to_path(points: list[tuple[float, float]]) -> str:
    whole = [(round(x), round(y)) for x, y in points]
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(whole)]
    return f"M{whole[0][0]} {whole[0][1]}l" + " ".join(f"{dx} {dy}" for dx, dy in steps) + "z"


def main() -> None:
    topology = json.loads(Path(sys.argv[1]).read_text())
    arcs = decode_arcs(topology)
    paths = []
    for geometry in topology["objects"]["land"]["geometries"]:
        polygons = geometry["arcs"] if geometry["type"] == "MultiPolygon" else [geometry["arcs"]]
        for polygon in polygons:
            for indices in polygon:
                outline = unwrap(ring(indices, arcs))
                if outline[0] != outline[-1]:
                    continue  # Antarctica circles the pole and never closes; the map ends north of it
                points = simplify([mercator(lon, lat) for lon, lat in outline])
                if len(points) > 3:
                    paths.append(to_path(points))
    out = Path(__file__).parent.parent / "site" / "land.txt"
    out.write_text("".join(paths))
    print(f"{out.name}: {len(paths)} rings, {out.stat().st_size} bytes")


if __name__ == "__main__":
    main()
