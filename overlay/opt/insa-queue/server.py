# INSA queue server - Python standard library only (no pip needed on your Pi OS)
import json, os, re, time, hmac, threading, asyncio, socket
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8080"))
PIN = os.environ.get("ADMIN_PIN", "1234")          # change this!
SAVE = os.path.join(HERE, "state.json")
SERVICES = ["appointment", "info", "other"]       # ቀጠሮ አለኝ / መረጃ ማግኘት / ሌላ
PAGES = {"/join": "join.html", "/lobby": "lobby.html", "/admin": "admin.html",
         "/static/qrcode.js": "qrcode.js", "/splash": "splash.html"}
LOCK = threading.Lock()

S = {"seq": 1, "q": [], "desks": [{"n": i, "open": i <= 3, "t": "", "phase": "idle" if i <= 3 else "closed"} for i in range(1, 6)],
     "call": {"id": 0, "t": "-", "n": 0}, "called": {}}
try:
    S = json.load(open(SAVE))
except Exception:
    pass
for _d in S["desks"]:                           # older saved files had no phase
    _d.setdefault("phase", ("serving" if _d.get("t") else "idle") if _d["open"] else "closed")

def save():
    try:
        json.dump(S, open(SAVE, "w"))
    except Exception:
        pass

def new_ticket(service):
    t = "V-%03d" % S["seq"]
    S["seq"] = S["seq"] % 999 + 1
    S["q"].append({"t": t, "s": service})
    return t

def eta(ahead):
    opened = max(1, len([d for d in S["desks"] if d["open"]]))
    return max(1, round((ahead + 1) * 2.5 / opened))

def public():
    return {"desks": S["desks"], "q": [x["t"] for x in S["q"][:8]], "waiting": len(S["q"]),
            "call": S["call"], "avg": eta(len(S["q"]))}

def purge():                                    # forget called tickets after 15 minutes
    now = time.time()
    for k in [k for k, v in S["called"].items() if not isinstance(v, dict) or now - v["at"] > 900]:
        del S["called"][k]

def admin_act(b):
    a, n = b.get("a"), int(b.get("n") or 0)
    d = next((x for x in S["desks"] if x["n"] == n), None)
    if a == "t" and d:                       # open / close a window
        d["open"] = not d["open"]; d["t"] = ""
        d["phase"] = "idle" if d["open"] else "closed"
    elif a == "c" and d and d["open"]:       # finished -> call next customer
        purge()
        if S["q"]:
            x = S["q"].pop(0); d["t"] = x["t"]; d["phase"] = "calling"
            S["called"][x["t"]] = {"d": n, "at": time.time()}
            S["call"] = {"id": int(time.time() * 1000), "t": x["t"], "n": n}
        else:                                # nobody waiting: window just becomes ready
            d["t"] = ""; d["phase"] = "idle"
    elif a == "v" and d and d["open"] and d["phase"] == "calling":   # customer arrived
        d["phase"] = "serving"
    elif a == "r" and d and d["open"] and d["t"]:   # recall
        S["call"] = {"id": int(time.time() * 1000), "t": d["t"], "n": n}
    elif a == "d" and d and d["open"]:       # finished
        d["t"] = ""; d["phase"] = "idle"
    elif a == "a":                           # add walk-in ticket
        s = b.get("s") if b.get("s") in SERVICES else "other"
        new_ticket(s)
    elif a == "x":                           # remove ticket from queue
        S["q"] = [x for x in S["q"] if x["t"] != b.get("t")]
    elif a == "z":                           # reset the day
        S.update({"seq": 1, "q": [], "called": {}, "call": {"id": 0, "t": "-", "n": 0}})
        for x in S["desks"]:
            x["t"] = ""; x["phase"] = "idle" if x["open"] else "closed"


# ---------------- VOICE (built in: makes its own clips, then caches them) ----------------
# Needs once:  pip install edge-tts   (and internet the first time). Without it the lobby
# falls back to the browser voice. After the clips exist on disk, no internet is needed.
MAXN = int(os.environ.get("MAX", "300"))
AM_VOICE = os.environ.get("AM_VOICE", "am-ET-MekdesNeural")
EN_VOICE = os.environ.get("EN_VOICE", "en-US-AriaNeural")
VDIR = os.path.join(HERE, "static", "voice")
AM_ONES = ["", "አንድ", "ሁለት", "ሦስት", "አራት", "አምስት", "ስድስት", "ሰባት", "ስምንት", "ዘጠኝ"]
AM_TENS = ["", "አሥር", "ሃያ", "ሠላሳ", "አርባ", "ሃምሳ", "ስድሳ", "ሰባ", "ሰማንያ", "ዘጠና"]
EN_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
EN_TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()

def am_words(n):
    out = []
    if n >= 100:
        h, n = divmod(n, 100)
        out.append("መቶ" if h == 1 else AM_ONES[h] + " መቶ")
    if 11 <= n <= 19:
        out.append("አሥራ " + AM_ONES[n - 10])
    elif n:
        t, o = divmod(n, 10)
        out += [w for w in (AM_TENS[t], AM_ONES[o]) if w]
    return " ".join(out)

def en_words(n):
    if n < 20: return EN_ONES[n]
    if n < 100: return EN_TENS[n // 10] + (" " + EN_ONES[n % 10] if n % 10 else "")
    return EN_ONES[n // 100] + " hundred" + (" " + en_words(n % 100) if n % 100 else "")

def clip_text(lang, name):
    if name == "intro": return "ቁጥር ቪ" if lang == "am" else "Number V"
    if name == "to":    return "ወደ መስኮት" if lang == "am" else "please go to window"
    if name == "go" and lang == "am": return "ይሂዱ"
    m = re.match(r"^([nw])(\d{1,3})$", name)
    if m and 1 <= int(m.group(2)) <= (999 if m.group(1) == "n" else 10):
        return (am_words if lang == "am" else en_words)(int(m.group(2)))
    return None

def make_clip(lang, name):
    path = os.path.join(VDIR, lang, name + ".mp3")
    if os.path.isfile(path): return True
    text = clip_text(lang, name)
    if not text: return False
    try:
        import edge_tts
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".%d.tmp" % threading.get_ident()
        voice = AM_VOICE if lang == "am" else EN_VOICE
        asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice, rate="-8%").save(tmp), 10))
        os.replace(tmp, path)
        return True
    except Exception:
        return False

def pregen():
    names = [("am", "intro"), ("am", "to"), ("am", "go"), ("en", "intro"), ("en", "to")]
    for w in range(1, 11): names += [("am", "w%d" % w), ("en", "w%d" % w)]
    for n in range(1, MAXN + 1): names += [("am", "n%d" % n), ("en", "n%d" % n)]
    try:
        import edge_tts  # noqa
    except Exception:
        print("voice: edge-tts not installed -> lobby uses the browser voice")
        return
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda a: make_clip(*a), names))
    print("voice: clips ready")


def lan_ip():                                   # the Pi's address on the network phones can reach
    try:
        k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        k.connect(("10.255.255.255", 1)); ip = k.getsockname()[0]; k.close()
        if ip: return ip
    except Exception:
        pass
    try:
        return socket.gethostbyname(socket.gethostname())
    except Exception:
        return "127.0.0.1"

def join_url():                                 # set PUBLIC_URL=http://192.168.4.1 to force it
    u = os.environ.get("PUBLIC_URL")
    if u: return u.rstrip("/") + "/join"
    return "http://%s%s/join" % (lan_ip(), "" if PORT == 80 else ":%d" % PORT)

class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path); p = u.path.rstrip("/") or "/"
        if p == "/":
            self.send_response(302); self.send_header("Location", "/join"); self.end_headers(); return
        if p in PAGES:
            ct = "application/javascript" if p.endswith(".js") else "text/html"
            return self.send(200, open(os.path.join(HERE, PAGES[p]), "rb").read(), ct)
        if p == "/api/info":
            return self.send(200, {"join": join_url()})
        if p == "/static/insa-logo.png":
            return self.send(200, open(os.path.join(HERE, "static", "insa-logo.png"), "rb").read(), "image/png")
        m = re.match(r"^/static/voice/(am|en)/([a-z0-9_]+)\.mp3$", p)   # voice clips (safe pattern)
        if m:
            f = os.path.join(HERE, "static", "voice", m.group(1), m.group(2) + ".mp3")
            if os.path.isfile(f) or make_clip(m.group(1), m.group(2)):
                return self.send(200, open(f, "rb").read(), "audio/mpeg")
            return self.send(404, {"error": "no clip"})
        with LOCK:
            if p == "/api/state":
                return self.send(200, public())
            if p == "/api/ticket":
                t = parse_qs(u.query).get("t", [""])[0]
                ids = [x["t"] for x in S["q"]]
                if t in ids:
                    i = ids.index(t)
                    return self.send(200, {"status": "waiting", "ahead": i, "eta": eta(i), "now": S["call"]["t"]})
                purge()
                if t in S["called"]:
                    c = S["called"][t]
                    return self.send(200, {"status": "called", "ahead": 0, "desk": c["d"] if isinstance(c, dict) else c, "now": t})
                return self.send(200, {"status": "gone"})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        p = urlparse(self.path).path.rstrip("/")
        try:
            b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except Exception:
            return self.send(400, {"error": "bad json"})
        with LOCK:
            if p == "/api/join":
                s = b.get("service")
                if s not in SERVICES or len(S["q"]) >= 300:
                    return self.send(400, {"error": "bad service or queue full"})
                t = new_ticket(s); save()
                return self.send(200, {"t": t})
            if p == "/api/leave":
                S["q"] = [x for x in S["q"] if x["t"] != b.get("t")]; save()
                return self.send(200, {"ok": True})
            if p == "/api/admin":
                if not hmac.compare_digest(str(b.get("pin", "")), PIN):
                    return self.send(401, {"error": "wrong pin"})
                admin_act(b); save()
                return self.send(200, {**public(), "list": S["q"]})
            if p == "/api/admin/state":
                if not hmac.compare_digest(str(b.get("pin", "")), PIN):
                    return self.send(401, {"error": "wrong pin"})
                return self.send(200, {**public(), "list": S["q"]})
        self.send(404, {"error": "not found"})

    def log_message(self, *a):
        pass

if __name__ == "__main__":
    print("INSA queue on port", PORT, "- /join  /lobby  /admin\nPhones join at:", join_url())
    threading.Thread(target=pregen, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
