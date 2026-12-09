"""Strict-schema Recipe Compiler (SIG-11): only catalog ids, only declared params, hard caps on signals/queries/tokens.
Anything unknown is rejected (never ignored), so a recipe cannot smuggle instructions or unbounded work."""
import hashlib, json

MAX_SIGNALS, MAX_QUERIES, MAX_TOKENS = 10, 50, 20000
TOP_KEYS = {"signals", "max_queries", "max_tokens"}

class RecipeError(ValueError):
    """Recipe violates the strict schema or caps."""

def _check(value, schema, where):
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict): raise RecipeError(f"{where}: object expected")
        props = schema.get("properties", {})
        extra = set(value) - set(props)
        if extra: raise RecipeError(f"{where}: unknown params {sorted(extra)}")
        for k, v in value.items(): _check(v, props[k], f"{where}.{k}")
    elif t == "string":
        if not isinstance(value, str) or len(value) > 120: raise RecipeError(f"{where}: string expected")
        if "enum" in schema and value not in schema["enum"]: raise RecipeError(f"{where}: not allowed")
    elif t == "integer":
        if not isinstance(value, int) or isinstance(value, bool): raise RecipeError(f"{where}: integer expected")
        if not schema.get("minimum", value) <= value <= schema.get("maximum", value): raise RecipeError(f"{where}: out of range")
    else:
        raise RecipeError(f"{where}: unsupported schema type")

def compile_recipe(recipe, catalog):
    if not isinstance(recipe, dict) or set(recipe) - TOP_KEYS: raise RecipeError("unknown top-level keys")
    sigs = recipe.get("signals")
    if not isinstance(sigs, list) or not 1 <= len(sigs) <= MAX_SIGNALS: raise RecipeError(f"1-{MAX_SIGNALS} signals required")
    mq, mt = recipe.get("max_queries", 10), recipe.get("max_tokens", 4000)
    if not isinstance(mq, int) or not 1 <= mq <= MAX_QUERIES: raise RecipeError("max_queries over cap")
    if not isinstance(mt, int) or not 1 <= mt <= MAX_TOKENS: raise RecipeError("max_tokens over cap")
    out, seen = [], set()
    for i, s in enumerate(sigs):
        if not isinstance(s, dict) or set(s) - {"id", "params"}: raise RecipeError(f"signals[{i}]: unknown keys")
        sid = s.get("id")
        if sid not in catalog: raise RecipeError(f"signals[{i}]: unknown catalog id")
        if sid in seen: raise RecipeError(f"signals[{i}]: duplicate")
        seen.add(sid)
        params = s.get("params", {})
        _check(params, catalog[sid]["params_schema"], f"signals[{i}].params")
        out.append({"id": sid, "params": params})
    compiled = {"signals": sorted(out, key=lambda x: x["id"]), "max_queries": mq, "max_tokens": mt}
    compiled["hash"] = hashlib.sha256(json.dumps(compiled, sort_keys=True).encode()).hexdigest()[:16]
    return compiled
