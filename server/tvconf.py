"""Settings that differ from one home to the next: addresses, Home Assistant, the weather location.

They live outside the repo in ~/.config/tvframe/config.env (KEY=value lines; see config.example.env), so the code
carries nothing about the house it runs in. An environment variable of the same name wins over the file, and
TVFRAME_CONFIG points at a different file. Everything is optional: a missing value turns its feature off.
"""
import ipaddress, json, os, re

PATH = os.path.expanduser(os.environ.get("TVFRAME_CONFIG", "~/.config/tvframe/config.env"))
# Where TV Frame lives: the code, and in folders git ignores, the library and everything built from it.
ROOT = os.path.abspath(os.environ.get("TVFRAME_HOME") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _load():
    d = {}
    try:
        for line in open(PATH):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                v = v.strip()
                if len(v) > 1 and v[0] == v[-1] and v[0] in "'\"":
                    v = v[1:-1]
                else:
                    v = re.split(r"\s+#", v, 1)[0]  # a comment after the value
                d[k.strip()] = v
    except OSError:
        pass
    d.update({k: v for k, v in os.environ.items() if k in d or k.startswith(("TVFRAME_", "HA_", "LIVE_"))})
    return d


_C = _load()


def get(key, default=""):
    return _C.get(key) or default


def get_json(key, default):
    try:
        return json.loads(_C[key]) if _C.get(key) else default
    except ValueError:
        return default


def path(key, default):
    return os.path.expanduser(get(key, default))


# this server, as the TV and phones on the LAN reach it (photo manager, map and thumbnail links)
HOST = get("TVFRAME_HOST", "127.0.0.1")
# More names the house reaches this server by, comma separated (a router DNS name such as frame.home.arpa). IP
# addresses on the LAN or tailnet, single-label names, .local, .lan, .home.arpa and .ts.net names need no entry.
ALLOWED_HOSTS = {h.strip().lower() for h in get("TVFRAME_ALLOWED_HOSTS").split(",") if h.strip()}
_CGNAT = ipaddress.ip_network("100.64.0.0/10")  # Tailscale


def host_ok(host):
    """Whether a Host header (or the host in an Origin) names this server the way the house reaches it. A web page
    elsewhere can point a public DNS name of its own at this box (DNS rebinding); such a name is refused."""
    h = (host or "").strip().lower()
    if h.startswith("["):
        h = h[1:].split("]")[0]
    elif h.count(":") == 1:
        h = h.split(":")[0]
    h = h.rstrip(".")
    if not h:
        return False
    if h in ("localhost", HOST.lower()) or h in ALLOWED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local or (ip.version == 4 and ip in _CGNAT)
    except ValueError:
        pass
    return "." not in h or h.endswith((".local", ".lan", ".home.arpa", ".ts.net"))


def origin_ok(origin):
    """Whether a browser Origin is the photo manager (Caddy on 8150) as the house reaches it."""
    m = re.fullmatch(r"https?://([^/]+):8150", origin or "")
    return bool(m) and host_ok(m.group(1))


def refused(handler):
    """True, after answering 403, when a request is not for us: a Host this box is not known by, or a browser
    request from a page that is not the photo manager. The TV app and scripts send no Origin and are let through
    on the Host alone."""
    origin = handler.headers.get("Origin")
    if host_ok(handler.headers.get("Host")) and (origin is None or origin_ok(origin)):
        return False
    body = b'{"ok": false, "error": "forbidden"}'
    handler.send_response(403)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
    return True


# the TV, for adb: host:port
TV = get("TVFRAME_TV")
# local time for schedules, logs and the glance screen
TZ = get("TVFRAME_TZ", "UTC")
# Home Assistant (optional): base URL and a long-lived access token in a 0600 file
HA_URL = get("HA_URL").rstrip("/")
HA_TOKEN_FILE = path("HA_TOKEN_FILE", "~/.config/tvframe/ha_token")
# Glance weather, air quality and sun times (optional)
LIVE_LAT, LIVE_LON, LIVE_PLACE = get("LIVE_LAT"), get("LIVE_LON"), get("LIVE_PLACE")


# The guest Wi-Fi card on Glance (needs ~/.config/tvframe/wifi_qr.json): auto (while Home Assistant says guests are
# over, from the "guests" entity in HA_ENTITIES; always when there is no such entity), always, or button (only when
# Up is pressed on the remote). In every mode Up brings the card up for a few minutes.
GUEST_WIFI = get("TVFRAME_GUEST_WIFI", "auto").lower()
if GUEST_WIFI not in ("auto", "always", "button"):
    GUEST_WIFI = "auto"


def on(key):
    return get(key).lower() in ("on", "yes", "true", "1")


# The online extras. Each is off unless its line says on; while off, TV Frame never contacts that service.
WEATHER = on("TVFRAME_WEATHER")       # Open-Meteo: weather and air quality
HEADLINES = on("TVFRAME_HEADLINES")   # NPR top stories RSS
# Headlines by level, shown in turn: "Label=feed; Label=feed", each feed an RSS address or google:US, google:WORLD
# or google:<place> (Google News). Empty: NPR's top stories.
NEWS_FEEDS = get("TVFRAME_NEWS_FEEDS")
PLACES = on("TVFRAME_PLACES")         # OpenStreetMap Nominatim and Overpass: place names for photo locations
MAPS = on("TVFRAME_MAPS")             # Esri World Imagery: satellite maps in the details panel
# Inside the TV Frame image (compose.yaml) every tool is at hand. Run straight on a server instead, the photo
# scorer runs in its own container, on the GPU through these docker run flags.
IN_DOCKER = os.environ.get("TVFRAME_IN_DOCKER") == "1"
DOCKER_GPU = get("TVFRAME_DOCKER_GPU", "--runtime=nvidia -e NVIDIA_VISIBLE_DEVICES=all").split()
if DOCKER_GPU == ["none"]:                      # no GPU: the scorer runs on the CPU
    DOCKER_GPU = []


def ha_token():
    try:
        return open(HA_TOKEN_FILE).read().strip()
    except OSError:
        return ""
