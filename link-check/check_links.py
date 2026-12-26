#!/usr/bin/env python3
"""Checks the web links used by The Pocket Advocate apps.

Use:  python3 check_links.py [files or folders] [--out report.txt]
It only opens pages. It never signs in, sends a form, calls or texts, and it never changes the app.
Results: WORKS, MOVED (works, new address), BROKEN (404 or like it), CHECK (site refused or did not answer).
A link in opened-by-hand.txt that turns robots away is listed as CHECK, never BROKEN.
Exit code is 1 if a link is BROKEN.
"""
import argparse, collections, concurrent.futures as cf, http.cookiejar, json, os, re, socket, ssl, sys, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "Mozilla/5.0 (compatible; LinkChecker/1.0)"
URL = re.compile(r"https?://[^\s\"'<>\\`\u201c\u201d]+")
SKIP_DIRS = {"Backups", "Pictures", "Website", "web-video", "Tools", ".git", "ParentAppAddition"}
SKIP_HOSTS = {"www.w3.org", "www.apple.com", "maps.apple.com"}
MISSING = re.compile(r"\b404\b|(page|file|content|site)\s+(you\S*\s+\w+\s+\w+\s+)?(was |is |could |can)?\s*(not|n[o']t)( be)? found|page (doesn.t|does not|no longer) exist|p[aá]gina no encontrada", re.I)


def collect(paths):
    found = collections.defaultdict(set)
    def add(text, where):
        for u in URL.findall(text):
            u = u.rstrip(".,;:!?)]}")
            if "\\(" in u or "%@" in u or urllib.parse.urlsplit(u).hostname in SKIP_HOSTS or not urllib.parse.urlsplit(u).hostname:
                continue
            found[u].add(where)
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.endswith("Tests")]
                for f in files:
                    if f.endswith((".swift", ".json", ".xcstrings")) and f != "Schools.json":
                        full = os.path.join(root, f)
                        add(open(full, encoding="utf-8", errors="replace").read(), os.path.relpath(full, p))
        else:
            add(open(p, encoding="utf-8", errors="replace").read(), os.path.basename(p))
    return found


def norm(u):
    s = urllib.parse.urlsplit(u)
    return (s.hostname or "").lower().removeprefix("www."), s.path.rstrip("/"), s.query


def check(url, tries=3, wait=25):
    last = ""
    for n in range(tries):
        try:
            jar = urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "en-US,en"})
            with urllib.request.build_opener(jar).open(req, timeout=wait) as r:
                body, final = r.read(400000).decode("utf-8", "replace"), r.geturl()
            t = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
            h = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.I | re.S)
            head = " | ".join(re.sub(r"<[^>]+>|\s+", " ", x.group(1)).strip() for x in (t, h) if x)[:200]
            if MISSING.search(head):
                return "BROKEN", final, "opens, but the page says: " + head
            if norm(final) != norm(url):
                if norm(url)[1] and not norm(final)[1]:
                    return "CHECK", final, "sent to the home page, so the real page may be gone"
                return "MOVED", final, head
            return "WORKS", final, head
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return "BROKEN", url, "error %d, page not found" % e.code
            last = "site answered with error %d" % e.code
            if e.code not in (408, 425, 429, 500, 502, 503, 504):
                break
        except urllib.error.URLError as e:
            if "Hostname mismatch" in str(e.reason):
                return "BROKEN", url, "browsers show a security warning (the site's certificate is for another address)"
            if isinstance(e.reason, ConnectionRefusedError) and n == tries - 1:
                return "BROKEN", url, "the site refused to connect"
            last = "could not connect: %s" % e.reason
            if isinstance(e.reason, socket.gaierror) and n == tries - 1:
                last = "web address not found, or no internet here"
        except (OSError, ssl.SSLError, ValueError) as e:
            last = "could not connect: %s" % e
        except Exception as e:
            last = type(e).__name__
        time.sleep(2 * (n + 1))
    return "CHECK", url, last


def main():
    a = argparse.ArgumentParser()
    a.add_argument("paths", nargs="*", default=[os.path.join(HERE, "..", "web2", "content.json")])
    a.add_argument("--out", default=None)
    a.add_argument("--list", action="store_true", help="only list the links")
    a = a.parse_args()
    links = collect(a.paths)
    if not links:
        sys.exit("No links found. Check the file or folder name.")
    if a.list:
        print("\n".join(sorted(links))); return
    with cf.ThreadPoolExecutor(8) as ex:
        res = dict(zip(links, ex.map(check, links)))
    known = set()
    path = os.path.join(HERE, "opened-by-hand.txt")
    if os.path.exists(path):
        known = {x.strip() for x in open(path, encoding="utf-8") if x.startswith("http")}
    for u, (kind, final, why) in list(res.items()):
        if u in known and kind in ("BROKEN", "CHECK"):
            res[u] = ("CHECK", final, why + "; this site turns robots away, and it opened in a real browser when last checked by hand")
    count = collections.Counter(r[0] for r in res.values())
    out = ["Links in the Pocket Advocate apps, checked " + time.strftime("%B %d, %Y"),
           "%d links: %s" % (len(res), ", ".join("%d %s" % (count[k], k) for k in ("WORKS", "MOVED", "BROKEN", "CHECK")))]
    for kind in ("BROKEN", "CHECK", "MOVED", "WORKS"):
        rows = sorted((u, r) for u, r in res.items() if r[0] == kind)
        if rows:
            out += ["", kind]
            for u, (_, final, why) in rows:
                out.append("  " + u + ("" if kind == "WORKS" else "\n      " + why + ("" if final == u else "\n      now at: " + final)))
    text = "\n".join(out) + "\n"
    print(text)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    sys.exit(1 if count["BROKEN"] else 0)


if __name__ == "__main__":
    main()
