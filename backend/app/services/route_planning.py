import asyncio
import math
from typing import Literal

from backend.app.integrations.amap import (
    AmapError,
    call_tool,
    configuration_error,
    request_route,
    upstream_error,
    with_deadline,
)


Mode = Literal["driving", "transit", "walking", "bicycling"]
MODE_LABELS = {"driving": "驾车", "transit": "公共交通", "walking": "步行", "bicycling": "骑行"}
Coordinate = tuple[float, float]


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _objects(value: object) -> list[dict]:
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _number(value: object) -> float | None:
    try:
        parsed = float(value) if isinstance(value, (int, float, str)) and not isinstance(value, bool) else -1
    except (ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) and parsed >= 0 else None


def _integer(value: object) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _coordinate(value: object) -> Coordinate | None:
    if not isinstance(value, str):
        return None
    try:
        lng, lat = map(float, value.split(","))
        if -180 <= lng <= 180 and -90 <= lat <= 90:
            return lng, lat
    except ValueError:
        pass
    return None


def _location_arg(location: Coordinate) -> str:
    return f"{location[0]:.12f}".rstrip("0").rstrip(".") + "," + f"{location[1]:.12f}".rstrip("0").rstrip(".")


def _place(poi: dict) -> dict:
    return {
        "id": _text(poi.get("id")),
        "name": _text(poi.get("name")),
        "address": _text(poi.get("address")),
        "city": _text(poi.get("city")) or _text(poi.get("cityname")),
    }


async def search_places(api_key: str, keywords: str) -> list[dict]:
    if not api_key:
        raise configuration_error()
    result = await with_deadline(call_tool(api_key, "maps_text_search", {"keywords": keywords}), 12)
    if not isinstance(result.get("pois"), list):
        raise upstream_error()
    places = {}
    for poi in _objects(result["pois"]):
        place = _place(poi)
        if place["id"] and place["name"]:
            places.setdefault(place["id"], place)
    return list(places.values())


async def _resolve_place(api_key: str, poi_id: str) -> dict:
    result = await call_tool(api_key, "maps_search_detail", {"id": poi_id})
    poi = _object(result.get("poi")) or next(iter(_objects(result.get("pois"))), result)
    place = _place(poi)
    location = _coordinate(poi.get("location"))
    if place["id"] != poi_id or not place["name"] or location is None:
        raise AmapError(404, "地点不存在或缺少可用坐标，请重新选择。")
    if not place["city"]:
        reverse = await call_tool(api_key, "maps_regeocode", {"location": _location_arg(location)})
        address = _object(_object(reverse.get("regeocode")).get("addressComponent")) or reverse
        place["city"] = _text(address.get("city")) or _text(address.get("province"))
    return {**place, "location": location}


def _append_geometry(segments: list[dict], kind: Mode, polyline: object) -> None:
    if not isinstance(polyline, str):
        return
    # 无效坐标会断开线段，避免跨越缺失的路线几何。
    path = []
    for point in polyline.split(";") + [""]:
        coordinate = _coordinate(point)
        if coordinate is not None:
            if not path or path[-1] != coordinate:
                path.append(coordinate)
            continue
        if len(path) > 1:
            previous = segments[-1] if segments else None
            if previous and previous["type"] == kind and previous["path"][-1] == path[0]:
                previous["path"].extend(path[1:])
            else:
                segments.append({"type": kind, "path": path})
        path = []


def _add_step(
    route: dict, value: dict, kind: Mode, *, line_name: str | None = None,
    stops: int | None = None, instruction: str = "",
) -> None:
    route["steps"].append({
        "instruction": instruction or _text(value.get("instruction")) or MODE_LABELS[kind],
        "distance": _integer(value.get("distance")) or 0,
        "duration": _integer(value.get("duration")),
        "type": kind,
        "line_name": line_name,
        "stops": stops,
    })
    _append_geometry(route["segments"], kind, value.get("polyline"))


def _add_transit(route: dict, value: dict) -> None:
    rides = 0
    for segment in _objects(value.get("segments")):
        for walking in _objects(_object(segment.get("walking")).get("steps")):
            _add_step(route, walking, "walking")
        lines = _objects(_object(segment.get("bus")).get("buslines"))
        railway = _object(segment.get("railway"))
        if _text(railway.get("name")) or _text(railway.get("trip")):
            lines.append(railway)
        # 同段的公交线路和火车候选仅绘制首条，避免把备选当成换乘。
        if lines:
            line = lines[0]
            name = _text(line.get("name")) or _text(line.get("trip"))
            departure = _text(_object(line.get("departure_stop")).get("name"))
            arrival = _text(_object(line.get("arrival_stop")).get("name"))
            instruction = f"乘坐 {name}" if name else "乘坐公共交通"
            if departure and arrival:
                instruction += f"，从{departure}到{arrival}"
            stops = _integer(line.get("via_num"))
            if stops is None and isinstance(line.get("via_stops"), list):
                stops = len(line["via_stops"])
            if line is railway:
                line = {**line, "duration": line.get("duration", line.get("time"))}
            _add_step(route, line, "transit", line_name=name or None, stops=stops, instruction=instruction)
            rides += 1
        taxi = _object(segment.get("taxi"))
        if taxi:
            _add_step(route, taxi, "driving", instruction="乘坐出租车")
    route["transfer_count"] = max(rides - 1, 0)


def _normalize_routes(mode: Mode, data: dict) -> list[dict]:
    options = data.get("transits" if mode == "transit" else "paths", [])
    if not isinstance(options, list):
        raise upstream_error()
    routes = []
    for index, value in enumerate(_objects(options), start=1):
        distance = _integer(value.get("distance"))
        duration = _integer(value.get("duration"))
        if distance is None or duration is None:
            continue
        route = {
            "id": f"{mode}-{index}",
            "label": f"{MODE_LABELS[mode]}方案 {index}",
            "distance": distance,
            "duration": duration,
            "cost": _number(value.get({"driving": "tolls", "transit": "cost"}.get(mode, "cost"))),
            "walking_distance": distance if mode == "walking" else _integer(value.get("walking_distance")),
            "transfer_count": None,
            "steps": [],
            "segments": [],
        }
        if mode == "transit":
            _add_transit(route, value)
        else:
            for step in _objects(value.get("steps")):
                _add_step(route, step, mode)
        routes.append(route)
    if options and not routes:
        raise upstream_error()
    return routes


async def _plan(api_key: str, mode: Mode, origin_id: str, destination_id: str) -> dict:
    results = await asyncio.gather(
        _resolve_place(api_key, origin_id), _resolve_place(api_key, destination_id), return_exceptions=True,
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result
    origin, destination = results
    if origin["location"] == destination["location"]:
        raise AmapError(422, "起点和终点不能是同一个地点。")
    params = {"origin": _location_arg(origin["location"]), "destination": _location_arg(destination["location"])}
    if mode == "transit":
        if not origin["city"] or not destination["city"]:
            raise AmapError(422, "无法确定起点或终点所在城市，请重新选择地点。")
        params.update(city=origin["city"], cityd=destination["city"])
    elif mode == "driving":
        params.update(extensions="all", strategy="10")
    result = await request_route(api_key, mode, params)
    return {"mode": mode, "origin": origin, "destination": destination, "routes": _normalize_routes(mode, result)}


async def plan_route(api_key: str, mode: Mode, origin_id: str, destination_id: str) -> dict:
    if not api_key:
        raise configuration_error()
    return await with_deadline(_plan(api_key, mode, origin_id, destination_id), 34)
