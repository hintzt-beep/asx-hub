import json, os
F = os.environ.get("FAKE_DB", "/tmp/fake_db.json")
def _db():
    try: return json.load(open(F))
    except Exception: return {}
def get(o, n, d): return _db().get(f"{o}/{n}", d)
def put(o, n, v):
    d = _db(); d[f"{o}/{n}"] = v; json.dump(d, open(F, "w"), default=str)
