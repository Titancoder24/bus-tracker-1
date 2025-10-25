import os
import sys
import threading
import time
from typing import Tuple

from geopy.distance import geodesic
import requests


HOME_LOCATION: Tuple[float, float] = (11.0522, 79.1914)
SCHOOL_LOCATION: Tuple[float, float] = (11.0853, 79.1206)

# Named stops (you can add more later with exact coords)
STOPS: list[tuple[str, Tuple[float, float]]] = [
    ("Arungal (Start)", HOME_LOCATION),
    ("Arungal Palyam", (11.0580, 79.1805)),
    ("Sathyanagar", (11.0705, 79.1580)),
    ("Karuppur", (11.0798, 79.1368)),
    ("Poyyur (School)", SCHOOL_LOCATION),
]

# Curved fallback polyline closely following the NH 81 corridor
DEFAULT_ROUTE: list[Tuple[float, float]] = [
    (11.0522, 79.1914),  # Arungal
    (11.0538, 79.1881),
    (11.0552, 79.1850),
    (11.0576, 79.1812),  # Arungal Palyam vicinity
    (11.0601, 79.1768),
    (11.0624, 79.1727),
    (11.0649, 79.1683),
    (11.0673, 79.1641),
    (11.0695, 79.1603),  # Sathyanagar vicinity
    (11.0718, 79.1562),
    (11.0743, 79.1518),
    (11.0766, 79.1475),
    (11.0786, 79.1429),
    (11.0798, 79.1368),  # Karuppur
    (11.0812, 79.1326),
    (11.0830, 79.1281),
    (11.0844, 79.1242),
    (11.0853, 79.1206),  # Poyyur School
]


def _downsample(points: list[Tuple[float, float]], max_points: int = 80) -> list[Tuple[float, float]]:
    if len(points) <= max_points:
        return points
    step = max(1, len(points) // max_points)
    trimmed = points[::step]
    if trimmed[-1] != points[-1]:
        trimmed.append(points[-1])
    return trimmed


def _fetch_osrm_route_via(stops: list[Tuple[float, float]]) -> list[Tuple[float, float]]:
    # OSRM expects lon,lat order
    coords = ";".join([f"{lon:.6f},{lat:.6f}" for lat, lon in stops])
    url = f"https://router.project-osrm.org/route/v1/driving/{coords}?overview=full&geometries=geojson"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("routes"):
            raise RuntimeError("no routes")
        geo = data["routes"][0]["geometry"]["coordinates"]  # list of [lon,lat]
        latlon = [(lat, lon) for lon, lat in geo]
        return _downsample(latlon, max_points=100)
    except Exception:
        return []


def _init_bus_route() -> list[Tuple[float, float]]:
    # Use named stops as waypoints to constrain route along NH 81
    via_stops = [loc for _, loc in STOPS]
    routed = _fetch_osrm_route_via(via_stops)
    return routed if routed else DEFAULT_ROUTE


# The active route used by simulation and map
BUS_ROUTE: list[Tuple[float, float]] = _init_bus_route()

_current_index: int = 0
_bus_speed_kmph: float = 40.0
_paused: bool = False
_worker_thread: threading.Thread | None = None
_stop_event = threading.Event()
_started: bool = False


def _move_bus() -> None:
    global _current_index
    while not _stop_event.is_set() and _current_index < len(BUS_ROUTE) - 1:
        if _paused:
            time.sleep(0.2)
            continue
        # Adjust interval by speed: 40 km/h base → 5s per step
        base_interval = 5.0
        speed = max(_bus_speed_kmph, 1.0)
        interval = base_interval * (40.0 / speed)
        time.sleep(max(0.2, interval))
        if _stop_event.is_set():
            break
        _current_index += 1


def ensure_started() -> None:
    global _worker_thread, _started
    if _started:
        return

    is_runserver = any(cmd in sys.argv for cmd in ("runserver",))
    if is_runserver and os.environ.get("RUN_MAIN") != "true":
        return

    _started = True
    _stop_event.clear()
    _worker_thread = threading.Thread(target=_move_bus, name="bus-sim-thread", daemon=True)
    _worker_thread.start()


def get_state() -> tuple[Tuple[float, float], float, float, int]:
    bus_location = BUS_ROUTE[_current_index]
    distance_left_km = geodesic(bus_location, SCHOOL_LOCATION).km
    eta_minutes = (distance_left_km / _bus_speed_kmph) * 60 if _bus_speed_kmph > 0 else 0.0
    return bus_location, distance_left_km, eta_minutes, _current_index


def _distance(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return geodesic(a, b).km


def _route_total_km() -> float:
    return sum(_distance(BUS_ROUTE[i], BUS_ROUTE[i + 1]) for i in range(len(BUS_ROUTE) - 1))


def _nearest_route_index(point: Tuple[float, float]) -> int:
    best_i = 0
    best_d = float("inf")
    for i, rp in enumerate(BUS_ROUTE):
        d = _distance(point, rp)
        if d < best_d:
            best_d = d
            best_i = i
    return best_i


_STOP_ROUTE_INDICES = [(_name, _nearest_route_index(_loc), _loc) for _name, _loc in STOPS]


def get_insights() -> dict:
    """Compute route insights and next stop ETA based on current index."""
    bus_location, distance_left_km, eta_minutes, current_idx = get_state()

    total_km = _route_total_km()
    traveled_km = sum(_distance(BUS_ROUTE[i], BUS_ROUTE[i + 1]) for i in range(max(current_idx, 0)))
    remaining_km = max(total_km - traveled_km, 0.0)
    progress_pct = (traveled_km / total_km * 100.0) if total_km > 0 else 0.0

    current_stop_name = STOPS[0][0]
    next_stop_name = STOPS[-1][0]
    next_stop_distance_km = distance_left_km
    next_stop_eta_min = eta_minutes
    for idx, (name, route_i, loc) in enumerate(_STOP_ROUTE_INDICES):
        if route_i <= current_idx:
            current_stop_name = name
            continue
        # First stop ahead of us
        next_stop_name = name
        next_stop_distance_km = _distance(bus_location, loc)
        next_stop_eta_min = (next_stop_distance_km / _bus_speed_kmph) * 60 if _bus_speed_kmph > 0 else 0.0
        break

    # Segment distances between named stops
    segments: list[dict] = []
    for i in range(len(STOPS) - 1):
        a_name, a_loc = STOPS[i]
        b_name, b_loc = STOPS[i + 1]
        segments.append({
            "from": a_name,
            "to": b_name,
            "km": _distance(a_loc, b_loc),
        })

    return {
        "bus_location": bus_location,
        "distance_left_km": distance_left_km,
        "eta_minutes": eta_minutes,
        "current_index": current_idx,
        "total_km": total_km,
        "traveled_km": traveled_km,
        "remaining_km": remaining_km,
        "progress_pct": progress_pct,
        "current_stop": current_stop_name,
        "next_stop": next_stop_name,
        "next_stop_distance_km": next_stop_distance_km,
        "next_stop_eta_min": next_stop_eta_min,
        "segments": segments,
        "stops": STOPS,
        "speed_kmph": _bus_speed_kmph,
        "paused": _paused,
    }


def set_speed(kmph: float) -> None:
    global _bus_speed_kmph
    _bus_speed_kmph = max(1.0, min(float(kmph), 120.0))


def pause() -> None:
    global _paused
    _paused = True


def resume() -> None:
    global _paused
    _paused = False


def toggle_pause() -> bool:
    global _paused
    _paused = not _paused
    return _paused


def is_paused() -> bool:
    return _paused


def get_speed() -> float:
    return _bus_speed_kmph


def stop() -> None:
    _stop_event.set()
    if _worker_thread and _worker_thread.is_alive():
        _worker_thread.join(timeout=1.0)


