def open_app(
    parameters=None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params = parameters or {}
    app_name = str(params.get("app_name", "") or params.get("name", "") or params.get("value", "")).strip()
    action = str(params.get("action", "open")).lower().strip()

    if not app_name:
        # Check if context can supply target
        from core.app_resolver import get_execution_context
        ctx = get_execution_context()
        if ctx.last_application:
            app_name = ctx.last_application

    if not app_name:
        return "No application name provided."

    if player:
        player.write_log(f"[open_app] {action} {app_name}")

    from core.app_resolver import AppController

    if action in ("close", "close_app", "kill", "terminate", "exit"):
        res = AppController.close(app_name)
        return res.get("message", f"Closed {app_name}.")

    res = AppController.launch(app_name)
    return res.get("message", f"Opened {app_name}.")


def close_app(
    parameters=None,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    params = parameters or {}
    app_name = str(params.get("app_name", "") or params.get("name", "") or params.get("value", "")).strip()
    if player:
        player.write_log(f"[close_app] {app_name}")
    from core.app_resolver import AppController
    res = AppController.close(app_name)
    return res.get("message", f"Closed {app_name}.")
