#!/usr/bin/env python3
"""Show why a working menu is not proof of a working order link.

Only fixed, read-only fixtures on this process's own 127.0.0.1 listeners.
No target arguments, redirects, proxy use, transactions, or provider changes.
"""
from contextlib import contextmanager
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json
import sys

LOOPBACK = "127.0.0.1"
LIMIT = 64_000
MENU = b"<h1>The Lunch Counter menu</h1><p>Grilled cheese $8</p><p>Tomato soup $6</p><p>Peach soda $4</p>"
PREORDER = b"<h1>The Lunch Counter preorder</h1><p>Grilled cheese $8</p><p>Tomato soup $6</p><p>Peach soda $4</p>"
CORRECT = "Correct order page reached; no transaction attempted"


class OrderLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and values.get("data-customer-job") == "order":
            self.links.append(values.get("href"))


@contextmanager
def fixture(routes, allowed_path):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            hits.append(self.path)
            status, headers, body = routes(self.path)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer((LOOPBACK, 0), Handler) as server:
        port = server.server_port
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            yield (f"http://{LOOPBACK}:{port}{allowed_path}", (port, allowed_path), hits)
        finally:
            server.shutdown()
            worker.join()


def get(url, approved):
    # We never pass a link from HTML to a URL opener. It must exactly match
    # a fixture address, and the dial always uses the hard-coded loopback host.
    if url not in approved:
        return None, "Destination not approved for this rehearsal"
    port, path = approved[url]
    connection = HTTPConnection(LOOPBACK, port, timeout=2)
    try:
        connection.request("GET", path)
        with connection.getresponse() as response:
            if response.status != 200:
                return None, f"HTTP {response.status}"
            if response.headers.get_content_type() != "text/html":
                return None, "Unexpected document"
            raw = response.read(LIMIT + 1)
            return (None, "Unexpected document") if len(raw) > LIMIT else (raw, None)
    except ConnectionRefusedError:
        return None, "Connection refused"
    except (OSError, HTTPException):
        return None, "Destination unavailable"
    finally:
        connection.close()


def receipt(home, approved):
    body, problem = get(home, approved)
    # This exact-byte signature is appropriate for our fixed fixture. It isn't
    # a generic claim about what a browser renders for an arbitrary website.
    signature = sha256(MENU).hexdigest() if body and body.startswith(MENU) else None
    links = OrderLinks()
    if body:
        links.feed(body.decode("utf-8"))
        links.close()
        if len(links.links) == 1:
            order, problem = get(links.links[0], approved)
        else:
            order, problem = None, "One explicit order link expected"
    else:
        order = None
    return {
        "menu": "seen" if signature else "not verified",
        "menu_signature": signature,
        "order_page": CORRECT if order == PREORDER else problem or "Wrong order page",
        "payment": "not tested",
        "email": "not tested",
    }


def expect(predicate, description):
    if not predicate:
        raise RuntimeError("Fixture proof failed: " + description)


def demo():
    state = {"links": [], "menu": MENU, "order_mode": "correct"}

    def menu_route(path):
        if path != "/":
            return 404, {}, b""
        links = "".join(
            f'<a data-customer-job="order" href="{escape(url, quote=True)}">Order</a>'
            for url in state["links"]
        ).encode("utf-8")
        return 200, {}, state["menu"] + links

    def old_order_route(path):
        return (200, {}, PREORDER) if path == "/order" else (404, {}, b"")

    def kept_order_route(path):
        if path != "/order":
            return 404, {}, b""
        if state["order_mode"] == "wrong":
            return 200, {}, b"<h1>Another restaurant</h1><p>Grilled cheese $8</p><p>Tomato soup $6</p><p>Peach soda $4</p>"
        if state["order_mode"] == "redirect":
            return 302, {"Location": state["redirect"]}, b""
        return 200, {}, PREORDER

    with fixture(kept_order_route, "/order") as kept, fixture(menu_route, "/") as replica:
        with fixture(old_order_route, "/order") as old:
            approved = {url: endpoint for url, endpoint, _ in (replica, old, kept)}
            state["links"] = [old[0]]
            before = receipt(replica[0], approved)
            expect(old[2] == ["/order"] and not kept[2], "first order must use the old listener")
            # Redirect to a valid page on another approved listener. A browser
            # following it would return HTTP 200, but this evidence won't.
            state["redirect"] = old[0]
            state["links"] = [kept[0]]
            state["order_mode"] = "redirect"
            redirect = receipt(replica[0], approved)
            expect(old[2] == ["/order"], "redirect must not send another request")
            state["links"] = [old[0]]
        # Fixture context exits and closes the old server's TCP listener.
        disconnected = receipt(replica[0], approved)
        state["links"] = [kept[0]]
        state["order_mode"] = "correct"
        restored = receipt(replica[0], approved)
        expect(kept[2] == ["/order", "/order"], "restored order must hit the kept listener")

        state["menu"] = MENU.replace(b"$8", b"$18")
        wrong_price = receipt(replica[0], approved)
        state["menu"] = MENU.replace(b"Grilled cheese", b"Grilled fish")
        wrong_item = receipt(replica[0], approved)
        state["menu"] = MENU
        state["order_mode"] = "wrong"
        wrong_order = receipt(replica[0], approved)

        hits = len(kept[2])
        state["links"] = [kept[0] + "?extra"]
        wrong_path = receipt(replica[0], approved)
        state["links"] = ["https://not-approved.example/order"]
        external = receipt(replica[0], approved)
        state["links"] = [kept[0], kept[0]]
        duplicate = receipt(replica[0], approved)
        expect(len(kept[2]) == hits, "unapproved and duplicate links must not dial order")

    steps = {
        "before": before,
        "old_fixture_shut_down": disconnected,
        "retargeted": restored,
    }
    controls = {
        "wrong_price": wrong_price,
        "wrong_item": wrong_item,
        "wrong_order": wrong_order,
        "redirect": redirect,
        "wrong_path": wrong_path,
        "unapproved_origin": external,
        "duplicate_order_link": duplicate,
    }
    expect(before["order_page"] == CORRECT, "old order page not verified")
    expect(disconnected["order_page"] == "Connection refused", "old listener not shown to be closed")
    expect(restored["order_page"] == CORRECT, "kept order page not verified")
    expect(all(row["menu_signature"] == sha256(MENU).hexdigest() for row in steps.values()),
           "menu changed during the order dependency rehearsal")
    expect(wrong_price["menu"] == wrong_item["menu"] == "not verified",
           "incorrect price or item must fail menu verification")
    expect(wrong_order["order_page"] == "Wrong order page", "wrong HTTP 200 was accepted")
    expect(redirect["order_page"] == "HTTP 302", "redirect was accepted")
    denied = "Destination not approved for this rehearsal"
    expect(wrong_path["order_page"] == external["order_page"] == denied, "unapproved link was accepted")
    expect(duplicate["order_page"] == "One explicit order link expected", "duplicate link was accepted")
    return {**steps, "negative_controls": controls}


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("No arguments supported. The rehearsal uses fixed loopback fixtures.")
    print(json.dumps(demo(), indent=2))
