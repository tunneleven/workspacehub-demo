"""Service Registry (vai tro Eureka). Service gui heartbeat moi giay, mat 3 giay thi bi loai."""
import html
import threading
import time

from common import App, Raw, EUREKA_PORT

app = App("eureka-server")
instances = {}  # (ten service, port) -> {pid, last}
lock = threading.Lock()


def alive():
    limit = time.time() - 3
    with lock:
        for key in [k for k, v in instances.items() if v["last"] < limit]:
            del instances[key]
        out = {}
        for (name, port), v in sorted(instances.items()):
            out.setdefault(name, []).append({"port": port, "pid": v["pid"]})
        return out


@app.route("POST", "/eureka/apps/{name}")
def heartbeat(req, name):
    port, pid = req.need("port", "pid")
    with lock:
        instances[(name, int(port))] = {"pid": int(pid), "last": time.time()}
    return {"status": "UP"}


@app.route("GET", "/eureka/apps")
def apps(req):
    return alive()


@app.route("GET", "/")
def dashboard(req):
    rows = "".join("<tr><td>%s</td><td>%d</td><td>%s</td></tr>" % (
        html.escape(name), len(items),
        ", ".join("UP :%d (pid %d)" % (i["port"], i["pid"]) for i in items))
        for name, items in alive().items())
    page = ("<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=2><title>Service Registry</title>"
            "<style>body{font:15px system-ui;margin:32px}td,th{padding:8px 14px;border-bottom:1px solid #ddd;"
            "text-align:left}</style><h2>Service Registry (mô phỏng Eureka)</h2>"
            "<table><tr><th>Application</th><th>Instances</th><th>Status</th></tr>" + rows + "</table>")
    return Raw(page.encode(), "text/html; charset=utf-8")


if __name__ == "__main__":
    app.serve(EUREKA_PORT, register=False)
