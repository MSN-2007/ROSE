"""
actions/smart_home.py — Home Assistant control over its REST API.

Reading state is Tier 0. Lights, switches, fans, scenes, media and climate are
Tier 1. Locks, covers, alarms and anything unrecognised are Tier 2 (broker).
"""
from __future__ import annotations

from typing import Any

import requests

_SHOWN = {"light", "switch", "fan", "scene", "media_player", "climate", "lock", "cover",
          "alarm_control_panel", "sensor", "binary_sensor", "input_boolean", "humidifier", "vacuum"}
_SERVICES = {
    "on": {"lock": "lock", "cover": "open_cover", "alarm_control_panel": "alarm_arm_away", "vacuum": "start"},
    "off": {"lock": "unlock", "cover": "close_cover", "alarm_control_panel": "alarm_disarm", "vacuum": "return_to_base"},
    "lock": {"lock": "lock"}, "unlock": {"lock": "unlock"},
    "open": {"cover": "open_cover"}, "close": {"cover": "close_cover"},
}


def _request(method: str, path: str, body: dict | None = None) -> Any:
    from connectors.connector_manager import get_connector_manager
    cfg = get_connector_manager().get_settings("home_assistant")
    if not cfg.get("url") or not cfg.get("token"):
        raise RuntimeError("Home Assistant is not connected. Add it in Connectors.")
    resp = requests.request(method, f"{cfg['url'].rstrip('/')}/api/{path}", json=body, timeout=10,
                            headers={"Authorization": f"Bearer {cfg['token']}"})
    if resp.status_code == 401:
        raise RuntimeError("Home Assistant rejected the access token.")
    resp.raise_for_status()
    return resp.json()


def list_entities() -> list[dict[str, Any]]:
    out = []
    for s in _request("GET", "states"):
        domain = s["entity_id"].split(".")[0]
        if domain in _SHOWN:
            attrs = s.get("attributes", {})
            unit = attrs.get("unit_of_measurement", "")
            out.append({"entity": s["entity_id"], "domain": domain, "name": attrs.get("friendly_name", s["entity_id"]),
                        "state": f"{s['state']} {unit}".strip(), "brightness": attrs.get("brightness")})
    return sorted(out, key=lambda e: (e["domain"], e["name"]))


def resolve_entity(name: str) -> str | None:
    """Entity id for an id or a friendly name; None when unknown or ambiguous."""
    wanted = name.strip().lower()
    entities = list_entities()
    exact = [e["entity"] for e in entities if wanted in (e["entity"].lower(), e["name"].lower())]
    if exact:
        return exact[0]
    partial = [e["entity"] for e in entities if wanted and wanted in e["name"].lower()]
    return partial[0] if len(partial) == 1 else None


def smart_home(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "list").lower().strip().replace("turn_", "")
    target = str(parameters.get("entity") or "").strip()
    try:
        if action in ("list", "status", "state") and not target:
            ents = list_entities()
            return "\n".join(f"- {e['name']}: {e['state']} ({e['entity']})" for e in ents[:60]) or "No devices found."
        entity = resolve_entity(target)
        if not entity:
            return f"I couldn't match '{target}' to exactly one device."
        domain = entity.split(".")[0]
        if action in ("list", "status", "state"):
            return f"{entity} is {_request('GET', f'states/{entity}')['state']}."
        data: dict[str, Any] = {"entity_id": entity}
        value = parameters.get("value")
        if action == "set" and value is not None:
            if domain == "light":
                service, data["brightness_pct"] = "turn_on", max(0, min(100, int(float(value))))
            elif domain == "climate":
                service, data["temperature"] = "set_temperature", float(value)
            elif domain == "cover":
                service, data["position"] = "set_cover_position", max(0, min(100, int(float(value))))
            else:
                return f"I can't set a value on a {domain}."
        elif action in _SERVICES and domain in _SERVICES[action]:
            service = _SERVICES[action][domain]
        elif action in ("on", "off", "toggle"):
            service = f"turn_{action}" if action != "toggle" else "toggle"
        else:
            return f"I can't '{action}' a {domain}."
        _request("POST", f"services/{domain}/{service}", data)
        return f"Done: {entity} {action}" + (f" to {value}" if value is not None else "") + "."
    except Exception as e:
        return f"Smart home error: {e}"
