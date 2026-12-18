"""HTTP layer: envelope checks, identity, argument validation, uniform responses."""
from fastapi import FastAPI, Request
from pydantic import ValidationError

from .errors import ToolError
from .store import store
from .tools import TOOLS
from . import auth

app = FastAPI(title="Alcovia assistant tools")
ROLES = {"teen", "parent", "coach"}


def ok(data):
    return {"ok": True, "data": data}


def fail(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


@app.get("/tools")
def list_tools():
    return [{"name": name, "description": desc, "input_schema": model.model_json_schema()}
            for name, (_, model, desc) in TOOLS.items()]


@app.post("/reset")
def reset():
    store.reset()
    return ok({"reset": True})


@app.post("/tools/{tool_name}")
async def call_tool(tool_name: str, request: Request):
    if tool_name not in TOOLS:
        return fail("not_found", f"Unknown tool '{tool_name}'. See GET /tools.")
    try:
        body = await request.json()
    except Exception:
        return fail("invalid_request", "Body must be valid JSON.")
    if not isinstance(body, dict):
        return fail("invalid_request", "Body must be a JSON object.")
    caller_id, role, args = body.get("caller_id"), body.get("role"), body.get("args", {})
    
    
    if args is None:
        args = {}
    if not isinstance(caller_id, str) or not caller_id.strip():
        return fail("invalid_request", "caller_id must be a non-empty string.")

    if role not in ROLES:
        return fail("invalid_request", "role must be one of: teen, parent, coach.")

    if not isinstance(args, dict):
        return fail("invalid_request", "args must be a JSON object.")

    fn, model, _ = TOOLS[tool_name]
    with store.lock:  # one action at a time: two requests cannot both pass the same check
        try:
            auth.require_caller(store, caller_id, role)  
            try:
                parsed = model.model_validate(args)
            except ValidationError as e:
                problems = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'args'}: {x['msg']}" for x in e.errors())
                raise ToolError("invalid_request", problems)
            return ok(fn(store, caller_id, role, parsed))
        except ToolError as e:
            return fail(e.code, e.message)
