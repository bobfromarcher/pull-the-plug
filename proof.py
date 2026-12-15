#!/usr/bin/env python3
"""Run a read-only website move rehearsal against fixed fictional fixtures.

Uses only the Python standard library. No user-supplied destinations, redirects,
proxies, order submission, quote submission, or live provider changes.
"""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from threading import Thread

LOOPBACK = "127.0.0.1"
BODY_LIMIT = 64_000
FIXED_PATHS = frozenset(("/", "/order", "/request-quote", "/workshop-hours", "/hours"))
DENIED = "Destination not approved for this rehearsal"
CORRECT_ORDER = "Correct order page reached; no transaction attempted"
CORRECT_QUOTE = "Correct quote page reached; no form submitted"
NOT_TESTED = (
    "payment",
    "email",
    "browser rendering, history and back/forward cache",
    "real forms, order fulfillment and quote delivery",
    "live hosts, DNS and TLS",
)
SCHEMA_VERSION = "0.2"


@dataclass(frozen=True)
class Scenario:
    slug: str
    label: str
    content: bytes
    item: bytes
    price: bytes
    action_path: str
    action_page: bytes
    action: str
    success: str

    @property
    def has_form(self):
        return self.action == "quote"


LUNCH = Scenario(
    "lunch-counter", "The Lunch Counter",
    b"<h1>The Lunch Counter menu</h1><p>Grilled cheese $8</p><p>Tomato soup $6</p><p>Peach soda $4</p>",
    b"Grilled cheese", b"$8", "/order",
    b"<h1>The Lunch Counter preorder</h1><p>Grilled cheese $8</p><p>Tomato soup $6</p><p>Peach soda $4</p>",
    "order", CORRECT_ORDER,
)
BIKE = Scenario(
    "bike-repair", "Sprocket & Spoke Bike Repair",
    b"<h1>Sprocket &amp; Spoke Bike Repair</h1><p>Flat repair $20</p><p>Safety check $15</p>",
    b"Flat repair", b"$20", "/request-quote",
    b"<h1>Sprocket &amp; Spoke quote request</h1><p>Fixture accepts no submissions.</p>",
    "quote", CORRECT_QUOTE,
)
SCENARIOS = {scenario.slug: scenario for scenario in (LUNCH, BIKE)}
HOURS = b"<h1>Workshop hours</h1><p>Tuesday to Saturday</p>"
FORM_FIELDS = (("email", "email", True), ("service", "text", True))


@dataclass(frozen=True)
class Endpoint:
    port: int
    path: str

    @property
    def url(self):
        return f"http://{LOOPBACK}:{self.port}{self.path}"


@dataclass(frozen=True)
class Read:
    status: int = 0
    location: str = ""
    body: bytes = b""
    problem: str = ""


class CustomerJobs(HTMLParser):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.links = []
        self.forms = []
        self._form = None

    def handle_starttag(self, tag, raw_attrs):
        attrs = dict(raw_attrs)
        is_job = attrs.get("data-customer-job") == self.kind
        if tag == "a" and is_job:
            self.links.append(attrs.get("href"))
        if tag == "form" and is_job:
            self._form = (attrs.get("method", "GET").upper(), attrs.get("action"), [])
            self.forms.append(self._form)
        if tag == "input" and self._form is not None:
            self._form[2].append((attrs.get("name"), attrs.get("type"), "required" in attrs))

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None


@contextmanager
def _fixture(routes):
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

        def do_POST(self):
            self.send_error(405, "Fixture does not accept submissions")

    with ThreadingHTTPServer((LOOPBACK, 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            yield server.server_port, hits
        finally:
            server.shutdown()
            worker.join()


def _read(endpoint):
    # Neither an HTML href nor Location is ever passed to a URL opener.
    # Only Endpoint objects built from our actual fixtures may reach here.
    if endpoint.path not in FIXED_PATHS:
        return Read(problem=DENIED)
    connection = HTTPConnection(LOOPBACK, endpoint.port, timeout=2)
    try:
        connection.request("GET", endpoint.path)
        with connection.getresponse() as response:
            if response.status != 200:
                return Read(response.status, response.getheader("Location") or "",
                            problem=f"HTTP {response.status}")
            if response.headers.get_content_type() != "text/html":
                return Read(response.status, problem="Unexpected document")
            body = response.read(BODY_LIMIT + 1)
            if len(body) > BODY_LIMIT:
                return Read(response.status, problem="Unexpected document")
            return Read(response.status, body=body)
    except ConnectionRefusedError:
        return Read(problem="Connection refused")
    except (OSError, HTTPException):
        return Read(problem="Destination unavailable")
    finally:
        connection.close()


def _job_get(home, jobs):
    endpoint = jobs.get(home)
    return _read(endpoint) if endpoint else Read(problem=DENIED)


def _stage(scenario, home, jobs):
    read = _read(home)
    signature = (sha256(scenario.content).hexdigest()
                 if read.body.startswith(scenario.content) else None)
    parser = CustomerJobs(scenario.action)
    action = read
    form = None
    if read.body:
        try:
            parser.feed(read.body.decode("utf-8"))
            parser.close()
        except UnicodeError:
            action = Read(problem="Unexpected document")
        else:
            if scenario.has_form:
                if len(parser.forms) != 1 or parser.links:
                    form = "One explicit quote form expected"
                else:
                    method, url, fields = parser.forms[0]
                    if method == "POST" and tuple(fields) == FORM_FIELDS:
                        form = "Required fields and POST declaration matched; no form submitted"
                        action = _job_get(url, jobs)
                    else:
                        form = "Unexpected quote form contract"
                if form.startswith(("One", "Unexpected")):
                    action = Read(problem=form)
            elif len(parser.links) == 1 and not parser.forms:
                action = _job_get(parser.links[0], jobs)
            else:
                action = Read(problem="One explicit order link expected")

    status = (scenario.success if action.body == scenario.action_page
              else action.problem or ("Wrong quote page" if scenario.has_form else "Wrong order page"))
    if scenario.has_form:
        return {"brochure": "seen" if signature else "not verified", "brochure_signature": signature,
                "quote_form": form or "not verified", "quote_page": status,
                "payment": "not tested", "email": "not tested"}
    return {"menu": "seen" if signature else "not verified", "menu_signature": signature,
            "order_page": status, "payment": "not tested", "email": "not tested"}


def _expect(predicate, description):
    if not predicate:
        raise RuntimeError("Fixture proof failed: " + description)


def _redirect_read(legacy, target):
    attempt = _read(legacy)
    matches = attempt.status == 301 and attempt.location == target.path
    # An independent GET to a known route is not following the Location header.
    target_read = _read(target)
    return {"http_status": attempt.status,
            "location_contract": "matched" if matches else "not matched",
            "target_signature": sha256(HOURS).hexdigest() if target_read.body == HOURS else None}


def demo(scenario=LUNCH):
    state = {"urls": [], "content": scenario.content, "mode": "correct",
             "method": "post", "field": "email", "legacy": (301, "/hours"), "hours": HOURS}

    def home_route(path):
        if path == "/hours":
            return 200, {}, state["hours"]
        if path == "/workshop-hours":
            status, target = state["legacy"]
            return status, ({"Location": target} if target is not None else {}), b""
        if path != "/":
            return 404, {}, b""

        def markup(url):
            address = escape(url, quote=True)
            if scenario.has_form:
                return (f'<form data-customer-job="quote" method="{state["method"]}" action="{address}">'
                        f'<input name="{state["field"]}" type="email" required>'
                        '<input name="service" type="text" required><button>Request a quote</button></form>')
            return f'<a data-customer-job="order" href="{address}">Order</a>'

        return 200, {}, state["content"] + "".join(map(markup, state["urls"])).encode("utf-8")

    def old_action(path):
        return (200, {}, scenario.action_page) if path == scenario.action_path else (404, {}, b"")

    def kept_action(path):
        if path != scenario.action_path:
            return 404, {}, b""
        if state["mode"] == "wrong":
            return 200, {}, b"<h1>Another business</h1>"
        if state["mode"] == "redirect":
            return 302, {"Location": state["redirect"]}, b""
        return 200, {}, scenario.action_page

    with _fixture(kept_action) as (kept_port, kept_hits), _fixture(home_route) as (home_port, home_hits):
        kept = Endpoint(kept_port, scenario.action_path)
        home = Endpoint(home_port, "/")
        with _fixture(old_action) as (old_port, old_hits):
            old = Endpoint(old_port, scenario.action_path)
            jobs = {endpoint.url: endpoint for endpoint in (old, kept)}
            state["urls"] = [old.url]
            before = _stage(scenario, home, jobs)
            _expect(old_hits == [scenario.action_path] and not kept_hits,
                    "first action must use the old listener")
            state.update(urls=[kept.url], mode="redirect", redirect=old.url)
            redirect = _stage(scenario, home, jobs)
            _expect(old_hits == [scenario.action_path], "redirect must not be followed")
            state["urls"] = [old.url]

        disconnected = _stage(scenario, home, jobs)
        state.update(urls=[kept.url], mode="correct")
        retargeted = _stage(scenario, home, jobs)
        _expect(kept_hits == [scenario.action_path, scenario.action_path],
                "restored action must hit the kept listener")

        state["content"] = scenario.content.replace(scenario.price, b"$999", 1)
        wrong_price = _stage(scenario, home, jobs)
        state["content"] = scenario.content.replace(scenario.item, b"Wrong service", 1)
        wrong_item = _stage(scenario, home, jobs)
        state.update(content=scenario.content, mode="wrong")
        wrong_page = _stage(scenario, home, jobs)

        pinned_hits = list(kept_hits)
        state["urls"] = [kept.url + "?extra"]
        wrong_path = _stage(scenario, home, jobs)
        state["urls"] = ["https://not-approved.example/action"]
        external = _stage(scenario, home, jobs)
        state["urls"] = [kept.url, kept.url]
        duplicate = _stage(scenario, home, jobs)

        controls = {
            "wrong_price": wrong_price,
            "wrong_item": wrong_item,
            ("wrong_quote" if scenario.has_form else "wrong_order"): wrong_page,
            "redirect": redirect,
            "wrong_path": wrong_path,
            "unapproved_origin": external,
            ("duplicate_quote_form" if scenario.has_form else "duplicate_order_link"): duplicate,
        }
        route = None
        if scenario.has_form:
            state.update(urls=[kept.url], method="get")
            wrong_method = _stage(scenario, home, jobs)
            state.update(method="post", field="other")
            wrong_field = _stage(scenario, home, jobs)
            controls.update(wrong_form_method=wrong_method, wrong_form_field=wrong_field)
            _expect(wrong_method["quote_form"] == wrong_field["quote_form"] ==
                    "Unexpected quote form contract", "wrong forms must not be approved")

            legacy, target = Endpoint(home_port, "/workshop-hours"), Endpoint(home_port, "/hours")

            def route_check():
                hits = len(home_hits)
                check = _redirect_read(legacy, target)
                _expect(home_hits[hits:] == [legacy.path, target.path],
                        "legacy request followed a redirect or failed to check its independent target")
                return check

            route = {"baseline": route_check()}
            state["legacy"] = (301, "/unexpected")
            route["wrong_location"] = route_check()
            state["legacy"] = (301, None)
            route["missing_location"] = route_check()
            state["legacy"] = (302, "/hours")
            route["wrong_status"] = route_check()
            state["legacy"] = (301, "/hours")
            state["hours"] = b"<h1>Wrong page</h1>"
            route["wrong_target_content"] = route_check()
            _expect(route["baseline"]["location_contract"] == "matched" and
                    route["baseline"]["target_signature"] == sha256(HOURS).hexdigest(),
                    "legacy route and independent target not verified")
            _expect(all(route[key]["location_contract"] == "not matched" for key in
                        ("wrong_location", "missing_location", "wrong_status")),
                    "invalid legacy redirect was accepted")
            _expect(route["wrong_target_content"]["location_contract"] == "matched" and
                    route["wrong_target_content"]["target_signature"] is None,
                    "an HTTP 200 with wrong target content was accepted")
        _expect(kept_hits == pinned_hits, "unapproved jobs or bad form contracts dialed the action")

    stages = {"before": before, "old_fixture_shut_down": disconnected, "retargeted": retargeted}
    page_key = "quote_page" if scenario.has_form else "order_page"
    body_key = "brochure" if scenario.has_form else "menu"
    _expect(before[page_key] == retargeted[page_key] == scenario.success, "correct action not verified")
    _expect(disconnected[page_key] == "Connection refused", "old listener not shown to be closed")
    expected_signature = sha256(scenario.content).hexdigest()
    _expect(all(row[body_key + "_signature"] == expected_signature for row in stages.values()),
            "the content changed during the rehearsal")
    _expect(wrong_price[body_key] == wrong_item[body_key] == "not verified",
            "wrong content must fail verification")
    _expect(wrong_page[page_key] == ("Wrong quote page" if scenario.has_form else "Wrong order page"),
            "wrong HTTP 200 was accepted")
    _expect(redirect[page_key] == "HTTP 302", "redirect was accepted")
    _expect(wrong_path[page_key] == external[page_key] == DENIED, "unapproved URL was accepted")
    _expect(duplicate[page_key] == ("One explicit quote form expected" if scenario.has_form
                                   else "One explicit order link expected"), "duplicate job accepted")

    receipt = {"schema_version": SCHEMA_VERSION, "fixture": scenario.slug, "title": scenario.label,
               **stages, "negative_controls": controls, "not_tested": list(NOT_TESTED)}
    if route:
        receipt["legacy_redirect"] = route
    return receipt


def markdown(receipts):
    lines = ["# Pull the Plug: local rehearsal", "",
             "Only fixed fictional fixtures were checked. No live site was tested."]
    for row in receipts:
        bike = row["fixture"] == BIKE.slug
        content = "brochure" if bike else "menu"
        action = "quote_page" if bike else "order_page"
        lines.extend(["", "## " + row["title"], "",
                      "| Stage | Content | Customer action |", "| --- | --- | --- |"])
        for key, label in (("before", "Original action"), ("old_fixture_shut_down", "Old host stopped"),
                           ("retargeted", "Action retargeted")):
            stage = row[key]
            lines.append(f"| {label} | {stage[content]} | {stage[action]} |")
        lines.extend(["", "Content SHA-256: " + row["before"][content + "_signature"],
                      f"Negative controls passed: {len(row['negative_controls'])}."])
        if bike:
            lines.extend([row["retargeted"]["quote_form"] + ".",
                          "Legacy route: 301 and exact destination matched. "
                          "The declared target was checked separately; no redirect was followed."])
    lines.extend(["", "Not tested: " + "; ".join(NOT_TESTED) + "."])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--fixture", choices=(*SCENARIOS, "all"), default=LUNCH.slug)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    selected = tuple(SCENARIOS.values()) if args.fixture == "all" else (SCENARIOS[args.fixture],)
    try:
        reports = [demo(scenario) for scenario in selected]
    except (OSError, RuntimeError) as exc:
        # RuntimeError describes a fixed invariant; OS error details might
        # contain local paths, so never include raw error details in output.
        message = str(exc) if type(exc) is RuntimeError else "Could not run loopback fixtures"
        print(message, file=sys.stderr)
        return 1
    if args.format == "markdown":
        print(markdown(reports))
    else:
        if args.fixture == "all":
            output = {"schema_version": SCHEMA_VERSION, "fixtures": reports}
        else:
            output = reports[0]
        print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
