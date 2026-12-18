#!/usr/bin/env python3
"""Reproduce Kavita serving the wrong page after an aborted image request.

Run it against a FRESH, THROWAWAY Kavita instance that has no users yet: it registers
the first admin with a random password (kept in memory only), creates a library at
--library, puts a synthetic 40-page CBZ there, scans it, then requests pages from
many threads while other requests are abandoned mid-flight. Every completed response
is compared with the page it should be, by SHA-256.

    python3 abort-race-repro.py --base-url http://127.0.0.1:5002 --library /tmp/repro-lib

Python 3.9+, standard library only. Never point it at a server you care about.
"""
import argparse, hashlib, json, os, random, secrets, socket, struct, threading, time
import urllib.error, urllib.parse, urllib.request, zipfile, zlib

PAGES = 40


def png(i):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    size = 16
    pixel = bytes([(i * 37) % 256, (i * 91) % 256, (i * 53) % 256])
    raw = b"".join(b"\x00" + pixel * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"page\x00%d" % i)
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class Kavita:
    def __init__(self, base_url):
        self.base = base_url.rstrip("/")
        parsed = urllib.parse.urlparse(self.base)
        self.host, self.port = parsed.hostname, parsed.port or 80
        self.token = None

    def api(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode())
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            raise SystemExit(f"{method} {path.split('?')[0]} -> HTTP {e.code}: {e.read()[:500]!r}")

    def raw_get(self, path, abandon_after=None):
        s = socket.create_connection((self.host, self.port), timeout=30)
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: {self.host}\r\nConnection: close\r\n\r\n".encode())
        if abandon_after is not None:
            time.sleep(abandon_after)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # reset, not FIN
            s.close()
            return None, None
        buf = b""
        while True:
            part = s.recv(65536)
            if not part:
                break
            buf += part
        s.close()
        head, _, body = buf.partition(b"\r\n\r\n")
        status = int(head.split(b" ", 2)[1])
        if b"transfer-encoding: chunked" in head.lower():
            out, rest = b"", body
            while True:
                size, _, rest = rest.partition(b"\r\n")
                size = int(size, 16)
                if size == 0:
                    break
                out, rest = out + rest[:size], rest[size + 2:]
            body = out
        return status, body


def setup(kavita, library):
    os.makedirs(os.path.join(library, "Repro"), exist_ok=True)
    expected = {}
    with zipfile.ZipFile(os.path.join(library, "Repro", "Repro v01.cbz"), "w") as z:
        for i in range(PAGES):
            data = png(i)
            z.writestr(f"{i:03d}.png", data)
            expected[i] = hashlib.sha256(data).hexdigest()

    password = secrets.token_urlsafe(18) + "Aa1!"
    user = kavita.api("POST", "/api/account/register", {"username": "repro", "password": password, "email": ""})
    kavita.token = user["token"]
    key = user.get("apiKey") or (user.get("authKeys") or [{}])[0].get("key")
    if not key:
        raise SystemExit("no API key in the registration response")

    kavita.api("POST", "/api/library/create", {
        "name": "Repro", "type": 0, "folders": [library], "fileGroupTypes": [1],
        "excludePatterns": [], "defaultLanguage": "", "metadataProvider": 3,
        "includeInDashboard": True, "includeInSearch": True})
    library_id = kavita.api("GET", "/api/library/libraries")[0]["id"]
    kavita.api("POST", f"/api/library/scan?libraryId={library_id}&force=true")
    for _ in range(120):
        try:
            volumes = kavita.api("GET", "/api/series/volumes?seriesId=1")
            if volumes and volumes[0].get("chapters"):
                return expected, key, volumes[0]["chapters"][0]["id"]
        except SystemExit:
            pass
        time.sleep(1)
    raise SystemExit("the scan did not produce a chapter")


def hammer(kavita, expected, key, chapter, rounds, readers, abandoners):
    stats = {"ok": 0, "wrong page": 0, "error": 0, "abandoned": 0}
    lock = threading.Lock()

    def path():
        return f"/api/reader/image?chapterId={chapter}&page={{}}&apiKey={key}"

    def reader():
        page = random.randrange(PAGES)
        try:
            status, body = kavita.raw_get(path().format(page))
            if status != 200:
                result = "error"
            elif hashlib.sha256(body).hexdigest() != expected[page]:
                result = "wrong page"
            else:
                result = "ok"
        except OSError:
            result = "error"
        with lock:
            stats[result] += 1

    def abandoner():
        try:
            kavita.raw_get(path().format(random.randrange(PAGES)),
                           abandon_after=random.choice([0, 0, 0.001, 0.003]))
        except OSError:
            pass
        with lock:
            stats["abandoned"] += 1

    for _ in range(rounds):
        threads = ([threading.Thread(target=reader) for _ in range(readers)]
                   + [threading.Thread(target=abandoner) for _ in range(abandoners)])
        random.shuffle(threads)
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", required=True, help="throwaway Kavita instance, e.g. http://127.0.0.1:5002")
    ap.add_argument("--library", required=True, help="empty folder that the instance can read")
    ap.add_argument("--rounds", type=int, default=300)
    ap.add_argument("--settle", type=int, default=30,
                    help="seconds to wait after the scan: its tail deletes caches of chapters nobody has a "
                         "reading session on, which would otherwise count as wrong pages here")
    args = ap.parse_args()

    kavita = Kavita(args.base_url)
    expected, key, chapter = setup(kavita, args.library)
    time.sleep(args.settle)
    print("without abandoned requests:", hammer(kavita, expected, key, chapter, 30, 12, 0))
    print("with abandoned requests:   ", hammer(kavita, expected, key, chapter, args.rounds, 12, 4))


if __name__ == "__main__":
    main()
