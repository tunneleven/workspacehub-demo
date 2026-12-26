"""Gia lap ha tang: RabbitMQ (topic exchange, queue ben, ack/nack, DLQ) va Redis (SETNX + TTL, cache).

Ban Spring Boot dung RabbitMQ va Redis that.
"""
import threading
import time
from collections import deque
from datetime import datetime

from common import App, INFRA_PORT, get_offset, set_offset

app = App("infra")

# ------------------------------------------------------------------- RabbitMQ
cond = threading.Condition()
queues = {}          # ten -> {"keys": [...], "ready": deque, "unacked": {tag: (msg, deadline)}}
event_log = deque(maxlen=100)
dead_letters = deque(maxlen=100)
tag_seq = [0]


def matches(pattern, key):
    def walk(p, k):
        if not p:
            return not k
        if p[0] == "#":
            return any(walk(p[1:], k[i:]) for i in range(len(k) + 1))
        return bool(k) and p[0] in ("*", k[0]) and walk(p[1:], k[1:])
    return walk(pattern.split("."), key.split("."))


@app.route("POST", "/publish")
def publish(req):
    b = req.body
    msg = {"eventId": b["eventId"], "routingKey": b["routingKey"], "publisher": b.get("publisher"),
           "payload": b["payload"], "attempts": 0}
    with cond:
        targets = [n for n, q in queues.items() if any(matches(k, msg["routingKey"]) for k in q["keys"])]
        for n in targets:
            queues[n]["ready"].append(dict(msg))
        event_log.appendleft(dict(msg, at=datetime.now().strftime("%H:%M:%S.%f")[:-3], queues=targets))
        cond.notify_all()
    return {"routed": targets}


@app.route("POST", "/queues/{name}")
def declare(req, name):
    with cond:
        q = queues.setdefault(name, {"keys": [], "ready": deque(), "unacked": {}})
        q["keys"] = req.body["keys"]
    return {"ok": True}


@app.route("GET", "/queues/{name}/next")
def next_message(req, name):
    deadline = time.time() + 2
    with cond:
        while True:
            q = queues.get(name)
            if q is None:
                return None
            for tag in [t for t, (_, d) in q["unacked"].items() if d < time.time()]:
                q["ready"].appendleft(q["unacked"].pop(tag)[0])  # consumer chet truoc khi ack
            if q["ready"]:
                msg = q["ready"].popleft()
                tag_seq[0] += 1
                q["unacked"][str(tag_seq[0])] = (msg, time.time() + 5)
                return dict(msg, tag=str(tag_seq[0]))
            left = deadline - time.time()
            if left <= 0:
                return None
            cond.wait(min(left, 0.5))


@app.route("POST", "/queues/{name}/ack")
def ack(req, name):
    with cond:
        queues[name]["unacked"].pop(req.body["tag"], None)
    return {"ok": True}


@app.route("POST", "/queues/{name}/nack")
def nack(req, name):
    with cond:
        item = queues[name]["unacked"].pop(req.body["tag"], None)
        if item:
            msg = item[0]
            msg["attempts"] += 1
            if msg["attempts"] >= 5:
                dead_letters.appendleft(msg)
            else:
                queues[name]["ready"].append(msg)
                cond.notify_all()
    return {"ok": True}


@app.route("GET", "/events")
def events(req):
    with cond:
        return {"events": list(event_log), "deadLetters": len(dead_letters),
                "queues": {n: len(q["ready"]) + len(q["unacked"]) for n, q in queues.items()}}


# ---------------------------------------------------------------------- Redis
store = {}  # key -> (value, het han)
store_lock = threading.Lock()


def _get(key):
    item = store.get(key)
    if item and item[1] < time.time():
        del store[key]
        return None
    return item[0] if item else None


@app.route("POST", "/redis/lock")
def lock_keys(req):
    """SETNX nguyen tu cho tat ca khoa (moi slot 30 phut mot khoa), kem TTL."""
    b = req.body
    with store_lock:
        if any(_get(k) is not None for k in b["keys"]):
            return {"acquired": False}
        for k in b["keys"]:
            store[k] = (b["token"], time.time() + b["ttl"])
    return {"acquired": True}


@app.route("POST", "/redis/unlock")
def unlock_keys(req):
    """Chi chu khoa (dung token) moi duoc xoa."""
    b = req.body
    with store_lock:
        for k in b["keys"]:
            if _get(k) == b["token"]:
                del store[k]
    return {"ok": True}


@app.route("POST", "/redis/set")
def redis_set(req):
    b = req.body
    with store_lock:
        store[b["key"]] = (b["value"], time.time() + b["ttl"])
    return {"ok": True}


@app.route("POST", "/redis/get")
def redis_get(req):
    with store_lock:
        return {"value": _get(req.body["key"])}


@app.route("POST", "/redis/del")
def redis_del(req):
    with store_lock:
        store.pop(req.body["key"], None)
    return {"ok": True}


# ------------------------------------------------------------- Dong ho + reset
@app.route("GET", "/clock")
def clock(req):
    return {"offset": get_offset()}


@app.route("POST", "/clock")
def set_clock(req):
    set_offset(req.body["offset"])
    return {"offset": get_offset()}


@app.route("POST", "/internal/reset")
def reset(req):
    set_offset(0)
    with cond:
        event_log.clear()
        dead_letters.clear()
        for q in queues.values():
            q["ready"].clear()
            q["unacked"].clear()
    with store_lock:
        for key in [k for k in store if not k.startswith("authz:")]:  # giu vai tro vua doi
            del store[key]
    return {"ok": True}


# Dong ho chi doi qua POST /clock, khong theo header cua tung request.
app.handle_offset = lambda req: None

if __name__ == "__main__":
    app.serve(INFRA_PORT, register=False)
