"""Reproduz o texto que o Postgres dá a um jsonb (e::text), para conferir md5 objeto a objeto."""
import json, hashlib
def jt(v):
    if isinstance(v, dict):
        ks = sorted(v.keys(), key=lambda k: (len(k.encode()), k.encode()))
        return "{" + ", ".join(json.dumps(k, ensure_ascii=False) + ": " + jt(v[k]) for k in ks) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(jt(x) for x in v) + "]"
    if v is True: return "true"
    if v is False: return "false"
    if v is None: return "null"
    return json.dumps(v, ensure_ascii=False)
def md5(v): return hashlib.md5(jt(v).encode()).hexdigest()
