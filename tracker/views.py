from django.http import JsonResponse
from django.shortcuts import render

import folium

from .simulation import (
    BUS_ROUTE,
    SCHOOL_LOCATION,
    ensure_started,
    get_state,
    get_insights,
    set_speed,
    toggle_pause,
)


def index(request):
    ensure_started()

    bus_location, distance_left_km, eta_minutes, current_index = get_state()
    insights = get_insights()

    m = folium.Map(location=bus_location, zoom_start=13)
    folium.Marker(SCHOOL_LOCATION, tooltip="■ Poyyur School", icon=folium.Icon(color="green")).add_to(m)
    folium.Marker(bus_location, tooltip=f"■ Bus (Stop {current_index + 1})", icon=folium.Icon(color="red")).add_to(m)
    folium.PolyLine(BUS_ROUTE, color="blue", weight=3, opacity=0.8).add_to(m)

    context = {
        "html_map": m._repr_html_(),
        "bus_location_str": f"{bus_location}",
        "distance_left_km": distance_left_km,
        "eta_minutes": eta_minutes,
        "current_index": current_index,
        "insights": insights,
    }
    return render(request, "tracker/index.html", context)


def api_state(request):
    ensure_started()
    return JsonResponse(get_insights())


def api_speed(request):
    try:
        speed = float(request.GET.get("kmph", "40"))
    except ValueError:
        speed = 40.0
    set_speed(speed)
    return JsonResponse({"ok": True, "speed_kmph": speed})


def api_toggle(request):
    paused = toggle_pause()
    return JsonResponse({"ok": True, "paused": paused})
