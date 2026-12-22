#!/usr/bin/env python3
import argparse
import calendar
import contextlib
import hashlib
import http.client
import io
import json
import ntpath
import os
import re
import socket
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

VERSION = "0.28.0"
EXPORTER = "skarn-compliance-export/" + VERSION
SCHEMA_VERSION = 1
POSIX = os.name == "posix"
REPLACE_ATTEMPTS = 5
REPLACE_BACKOFF_SECONDS = 0.1
KEY_ENV = "ANTHROPIC_COMPLIANCE_ACCESS_KEY"
KEY_ADMISSION = re.compile(r"[A-Za-z0-9_-]{20,}")
KEY_ADMISSION_TEXT = "20 or more characters from [A-Za-z0-9_-]"
SESSION_ID_RE = re.compile(r"[A-Za-z0-9_]{1,128}")
ORGANIZATION_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
ADMISSION_MAX_LENGTH = 128
RESERVED_STEMS = frozenset(("CON", "PRN", "AUX", "NUL") + tuple("COM%d" % n for n in range(1, 10))
                           + tuple("LPT%d" % n for n in range(1, 10)))
REFUSAL_NOTICES = {
    "reserved": "export: a session or organization id equal to a Windows reserved device name was refused and recorded as schema",
    "length": "export: a session or organization id longer than 128 characters was refused and recorded as schema",
    "collision": "export: a session id differing only by letter case from a transcript already in its organization directory was refused rather than written over it, and recorded as schema",
}
RFC3339_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:\d{2})")
CANONICAL_BASE_URL = "https://api.anthropic.com"
CANONICAL_HOST = "api.anthropic.com"
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")
LIST_PATH = "/v1/compliance/apps/sessions/local"
LIST_LIMIT = 500
MESSAGES_LIMIT = 1000
REQUEST_TIMEOUT_SECONDS = 30.0
MIN_REQUEST_INTERVAL_SECONDS = 0.125
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 1.0
BACKOFF_CAP_SECONDS = 60.0
WALK_DEADLINE_SECONDS = 24 * 3600
MAX_WALK_ATTEMPTS = 3
DEFAULT_MAX_WAIT_SECONDS = 300
DEFAULT_OVERLAP_MINUTES = 10
DEFAULT_MAX_BYTES = -1
WATERMARK_FILE = ".watermark.json"
RUN_LOG_FILE = "export-log.jsonl"
SELF_TEST_KEY = "self-test-key-000000000000000000"
SELF_TEST_SINCE = "2026-07-01T00:00:00Z"
DEFAULT_CORPUS = os.path.join("tests", "fixtures", "compliance", "server")
SCENARIOS = ("happy-path", "pass-through", "text-truncated-finite", "truncated-refetch",
             "rate-limited", "expired-cursor", "server-error", "missing-session")
GENERIC_FAILURE = ("export refused: the access key was found in data about to be written or "
                   "printed; nothing further was written")
CORPUS_ABSENT = ("self-test: corpus directory not found; clone "
                 "https://github.com/skarn-security/skarn-dist and pass "
                 "tests/fixtures/compliance/server")
PROFILE_MAX_STRING_BYTES = 64
PROFILE_IDENTIFIER_RE = re.compile(r"(?:^|[^A-Za-z0-9])(?:clls|clsm|user|wrkspc)_[A-Za-z0-9]{10,}")
PROFILE_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
VENDOR_MARKERS = ("[image content not shown]", "[system prompt content not shown]",
                  "[conversation history compacted to save context]")
VENDOR_NONTEXT_MARKER = re.compile(r"\[[0-9]+ non-text item\(s\) not shown\]")
PROFILE_ENUM_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")
PROFILE_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,31}(?:\.[a-z][a-z0-9_]{0,31})?")
PROFILE_NAME_ALLOWLIST = ("schemaVersion",)
SELF_TEST_PREFIX = "skarn-compliance-selftest-"
EXPIRED_CURSOR_TEXT = "cursor has expired"
REQUEST_VOCABULARY = (LIST_PATH, "messages", "page", "limit", "order", "asc", "tool_use_input_max_bytes",
                      "tool_result_max_bytes", "updated_at.gte", "created_at.gte", "created_at.lt",
                      "x-api-key", "accept", "application/json", "user-agent", EXPORTER,
                      str(LIST_LIMIT), str(MESSAGES_LIMIT), str(DEFAULT_MAX_BYTES))

ERROR_CLASS = {
    "auth": "terminal", "not_found": "terminal", "rate_limited_exhausted": "retryable",
    "server_error_exhausted": "retryable", "transport_exhausted": "retryable",
    "protocol_status": "terminal", "cursor_expired_exhausted": "retryable",
    "cursor_cycle": "retryable", "schema": "schema", "serialization": "schema",
    "key_reflected": "terminal", "unclassified": "retryable",
}
RUN_LOG_KEYS = ("run_id", "started", "finished", "list_walks", "sessions_listed",
                "sessions_written", "messages_written", "truncated_blocks_seen",
                "unavailable_turns_seen", "files", "errors")

OK = "ok"
NOT_FOUND = "not_found"
RATE_LIMITED = "rate_limited_exhausted"
SERVER_ERROR = "server_error_exhausted"
TRANSPORT = "transport_exhausted"
PROTOCOL = "protocol_status"
EXPIRED_CURSOR = "expired_cursor"
SCHEMA = "schema"


def session_id_admissible(session_id):
    return SESSION_ID_RE.fullmatch(session_id) is not None and session_id.upper() not in RESERVED_STEMS


def organization_admissible(organization):
    return ORGANIZATION_RE.fullmatch(organization) is not None and organization.upper() not in RESERVED_STEMS


def refusal_rule(value):
    if len(value) > ADMISSION_MAX_LENGTH:
        return "length"
    if value.upper() in RESERVED_STEMS:
        return "reserved"
    return None


class RefusalNotices:
    def __init__(self, output):
        self.output = output
        self.fired = set()

    def refuse(self, rule):
        if rule is None or self.output is None or rule in self.fired:
            return
        self.fired.add(rule)
        self.output.err(REFUSAL_NOTICES[rule])


class Fatal(Exception):
    def __init__(self, message, entry=None):
        Exception.__init__(self, message)
        self.message = message
        self.entry = entry


class KeyReflected(Exception):
    pass


class RedirectRefused(Exception):
    def __init__(self, status):
        Exception.__init__(self, "redirect refused")
        self.status = status


class TransportFailure(Exception):
    pass


class ProfileRefused(Exception):
    pass


class ParserExit(Exception):
    def __init__(self, code):
        Exception.__init__(self, "parser exit")
        self.code = code


def lower_hex_escapes(text):
    return re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), text)


class KeyShield:
    def __init__(self, keys):
        forms = []
        if isinstance(keys, str):
            keys = [keys]
        for key in keys:
            if not key:
                continue
            quoted = urllib.parse.quote(key, safe="")
            for form in (key, json.dumps(key)[1:-1], key.encode("unicode_escape").decode("ascii"),
                         repr(key)[1:-1], quoted, lower_hex_escapes(quoted)):
                if form and form not in forms:
                    forms.append(form)
        self.needles = tuple(forms)
        self.byte_needles = tuple(n.encode("utf-8") for n in self.needles)

    def hit_text(self, text):
        return any(n in text for n in self.needles)

    def hit_bytes(self, data):
        return any(n in data for n in self.byte_needles)

    def inspect(self, value):
        stack = [value]
        while stack:
            item = stack.pop()
            if isinstance(item, str):
                if self.hit_text(item):
                    raise KeyReflected()
            elif isinstance(item, (bytes, bytearray)):
                if self.hit_bytes(bytes(item)):
                    raise KeyReflected()
            elif isinstance(item, dict):
                stack.extend(item.keys())
                stack.extend(item.values())
            elif isinstance(item, (list, tuple)):
                stack.extend(item)
        return value

    def check_bytes(self, data):
        if self.hit_bytes(data):
            raise KeyReflected()
        return data


class Output:
    def __init__(self, shield):
        self.shield = shield

    def line(self, stream, text):
        self.shield.inspect(text)
        data = (text + "\n").encode("utf-8")
        self.shield.check_bytes(data)
        stream.write(text + "\n")
        stream.flush()

    def err(self, text):
        self.line(sys.stderr, text)

    def out(self, text):
        self.line(sys.stdout, text)


def parse_rfc3339(text):
    if not isinstance(text, str):
        return None
    m = RFC3339_RE.fullmatch(text)
    if not m:
        return None
    try:
        base = datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    micro = int((m.group(2) or "0")[:6].ljust(6, "0"))
    base = base.replace(microsecond=micro)
    offset = m.group(3)
    if offset != "Z":
        hours, minutes = int(offset[1:3]), int(offset[4:6])
        if hours > 23 or minutes > 59:
            return None
        sign = 1 if offset[0] == "+" else -1
        base -= sign * timedelta(hours=hours, minutes=minutes)
    return base


def format_rfc3339(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch_seconds(moment):
    return calendar.timegm(moment.astimezone(timezone.utc).timetuple())


def json_type(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if value is None:
        return "null"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def validate_base_url(text):
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        raise Fatal("--base-url carries a control byte")
    parts = urllib.parse.urlsplit(text)
    if "@" in parts.netloc:
        raise Fatal("--base-url must not carry userinfo")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise Fatal("--base-url must be an origin with no path, query or fragment")
    try:
        port = parts.port
    except ValueError:
        raise Fatal("--base-url carries a non-numeric port")
    host = (parts.hostname or "").lower()
    if parts.scheme == "https":
        if host != CANONICAL_HOST or port not in (None, 443):
            raise Fatal("--base-url must be %s or a loopback http origin" % CANONICAL_BASE_URL)
        return CANONICAL_BASE_URL
    if parts.scheme == "http":
        if host not in LOOPBACK_HOSTS:
            raise Fatal("--base-url over http must name a loopback host (127.0.0.1, localhost or [::1])")
        return "http://" + parts.netloc
    raise Fatal("--base-url must use https for the canonical origin or http for loopback")


def is_loopback(base_url):
    return base_url.startswith("http://")


class RawResponse:
    def __init__(self, status, headers, body, reason=""):
        self.status = status
        items = headers.items() if isinstance(headers, dict) else headers
        self.pairs = [(str(k).lower(), str(v)) for k, v in items]
        self.headers = dict(self.pairs)
        self.body = body
        self.reason = reason


class RefuseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RedirectRefused(code)


class Transport:
    def __init__(self, base_url, timeout):
        self.base_url = base_url
        self.timeout = timeout
        handlers = [RefuseRedirects()]
        if is_loopback(base_url):
            handlers.append(urllib.request.ProxyHandler({}))
        self.opener = urllib.request.build_opener(*handlers)

    def get(self, path, query, headers):
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read()
                return RawResponse(response.status, response.headers.items(), body, response.reason)
        except RedirectRefused:
            raise
        except urllib.error.HTTPError as err:
            if 300 <= err.code < 400:
                raise RedirectRefused(err.code)
            try:
                body = err.read()
            except (OSError, ValueError, http.client.HTTPException):
                body = b""
            return RawResponse(err.code, err.headers.items(), body, err.reason)
        except (urllib.error.URLError, http.client.HTTPException, socket.timeout, OSError,
                ValueError) as err:
            raise TransportFailure(type(err).__name__)


class ReplayTransport:
    def __init__(self, routes, bodies, fallback):
        self.routes = routes
        self.bodies = bodies
        self.fallback = fallback
        self.spent = set()
        self.requests = []
        self.mutate = None

    @classmethod
    def from_dir(cls, path):
        with open(os.path.join(path, "routes.json"), "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        bodies = {}
        for route in manifest["routes"]:
            name = route["body_file"]
            if name not in bodies:
                with open(os.path.join(path, name), "rb") as fh:
                    bodies[name] = fh.read()
        return cls(manifest["routes"], bodies, manifest["fallback"])

    def matches(self, route, path, query):
        if route["method"] != "GET" or route["path"] != path:
            return False
        for key, want in route["query"].items():
            if want is None:
                if key in query:
                    return False
            elif query.get(key) != want:
                return False
        return True

    def response_for(self, route):
        return RawResponse(route["status"], route["headers"], self.bodies[route["body_file"]], "")

    def get(self, path, query, headers):
        self.requests.append({"path": path, "query": dict(query), "headers": dict(headers)})
        raw = None
        for index, route in enumerate(self.routes):
            if index in self.spent or not self.matches(route, path, query):
                continue
            if route["once"]:
                self.spent.add(index)
            raw = self.response_for(route)
            break
        if raw is None:
            for route in self.routes:
                if route["name"] == self.fallback:
                    raw = self.response_for(route)
                    break
        if raw is None:
            raise TransportFailure("no route")
        if self.mutate is not None:
            raw = self.mutate(path, query, headers, raw)
        return raw


class Outcome:
    def __init__(self, kind, status=None, request_id="", body=None, headers=None):
        self.kind = kind
        self.status = status
        self.request_id = request_id
        self.body = body
        self.headers = headers or {}


def error_entry(session_id, message, status):
    return {"session_id": session_id, "class": ERROR_CLASS[message], "status": status,
            "message": message}


def retry_after_seconds(value, now):
    if value is None:
        return None
    text = value.strip()
    if re.fullmatch(r"[0-9]+", text):
        return float(int(text))
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0.0, (moment - now).total_seconds())


def looks_expired_cursor(body, query):
    if "page" not in query or not isinstance(body, dict):
        return False
    error = body.get("error")
    if not isinstance(error, dict) or error.get("type") != "invalid_request_error":
        return False
    message = error.get("message")
    return isinstance(message, str) and EXPIRED_CURSOR_TEXT in message.lower()


class Client:
    def __init__(self, transport, key, shield, clock, sleep, now, max_wait_seconds, output):
        self.transport = transport
        self.key = key
        self.shield = shield
        self.clock = clock
        self.sleep = sleep
        self.now = now
        self.max_wait_seconds = float(max_wait_seconds)
        self.output = output
        self.last_request_at = None

    def pace(self):
        if self.last_request_at is not None:
            wait = self.last_request_at + MIN_REQUEST_INTERVAL_SECONDS - self.clock()
            if wait > 0:
                self.sleep(wait)
        self.last_request_at = self.clock()

    def backoff(self, attempt):
        return min(BACKOFF_BASE_SECONDS * (2 ** (attempt - 1)), BACKOFF_CAP_SECONDS)

    def within_budget(self, delay, waited):
        return delay <= self.max_wait_seconds and waited + delay <= self.max_wait_seconds

    def parse_body(self, raw):
        try:
            body = json.loads(raw.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        self.shield.inspect(body)
        return body

    def get(self, path, query):
        attempt = 0
        waited = 0.0
        headers = {"x-api-key": self.key, "accept": "application/json", "user-agent": EXPORTER}
        self.shield.inspect([path, query])
        while True:
            attempt += 1
            self.pace()
            try:
                raw = self.transport.get(path, query, headers)
            except RedirectRefused as err:
                raise Fatal("the destination answered with a redirect, which the exporter never follows",
                            error_entry(None, "unclassified", err.status))
            except TransportFailure:
                if attempt >= MAX_ATTEMPTS:
                    return Outcome(TRANSPORT)
                delay = self.backoff(attempt)
                if not self.within_budget(delay, waited):
                    return Outcome(TRANSPORT)
                waited += delay
                self.sleep(delay)
                continue
            self.shield.check_bytes(raw.body)
            self.shield.inspect(raw.pairs)
            self.shield.inspect(raw.reason)
            status = raw.status
            request_id = raw.headers.get("request-id", "")
            if status == 200:
                body = self.parse_body(raw)
                if body is None:
                    return Outcome(SCHEMA, status, request_id, None, raw.headers)
                return Outcome(OK, status, request_id, body, raw.headers)
            if status in (401, 403):
                raise Fatal("the access key was refused by the API (HTTP %d): it is invalid, revoked, "
                            "or lacks read:compliance_user_data" % status,
                            error_entry(None, "auth", status))
            if status == 404:
                return Outcome(NOT_FOUND, status, request_id, None, raw.headers)
            if status == 429:
                delay = retry_after_seconds(raw.headers.get("retry-after"), self.now())
                if delay is None:
                    delay = self.backoff(attempt)
                    self.output.err("export: retry-after header absent or unusable on attempt %d; "
                                    "using the backoff delay instead" % attempt)
                if attempt >= MAX_ATTEMPTS or not self.within_budget(delay, waited):
                    return Outcome(RATE_LIMITED, status, request_id, None, raw.headers)
                waited += delay
                self.sleep(delay)
                continue
            if status == 400:
                body = self.parse_body(raw)
                if looks_expired_cursor(body, query):
                    return Outcome(EXPIRED_CURSOR, status, request_id, None, raw.headers)
                return Outcome(PROTOCOL, status, request_id, None, raw.headers)
            if 500 <= status <= 599:
                self.parse_body(raw)
                if raw.headers.get("x-should-retry", "").strip().lower() == "false":
                    return Outcome(SERVER_ERROR, status, request_id, None, raw.headers)
                if attempt >= MAX_ATTEMPTS:
                    return Outcome(SERVER_ERROR, status, request_id, None, raw.headers)
                delay = self.backoff(attempt)
                if not self.within_budget(delay, waited):
                    return Outcome(SERVER_ERROR, status, request_id, None, raw.headers)
                waited += delay
                self.sleep(delay)
                continue
            return Outcome(PROTOCOL, status, request_id, None, raw.headers)


def outcome_message(outcome):
    if outcome.kind == SCHEMA:
        return "schema"
    return outcome.kind


def outcome_status(outcome):
    if outcome.kind in (TRANSPORT, SCHEMA):
        return None
    return outcome.status


class WalkResult:
    def __init__(self, kind, attempts=None, request_id="", status=None, outcome=None):
        self.kind = kind
        self.attempts = attempts or []
        self.request_id = request_id
        self.status = status
        self.outcome = outcome

    @property
    def pages(self):
        return self.attempts[-1] if self.attempts else []


def restrict_new_file(fd):
    if POSIX:
        os.fchmod(fd, 0o600)


def restrict_new_directory(path):
    if POSIX:
        os.chmod(path, 0o700)


def tighten_directory(path):
    if not POSIX:
        return False
    mode = os.stat(path).st_mode & 0o777
    if mode & 0o077:
        os.chmod(path, 0o700)
        return True
    return False


class DirectoryFlushNotice:
    def __init__(self, output):
        self.output = output
        self.fired = False

    def __call__(self):
        if not self.fired:
            self.fired = True
            self.output.err("export: the directory entry for a written file was not flushed on this platform; "
                            "a crash before the operating system writes it back can lose the most recent rename")


def write_atomic(directory, final_path, data, mtime=None, notice=None):
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".export-", suffix=".tmp")
    try:
        restrict_new_file(fd)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if mtime is not None:
            os.utime(tmp, (mtime, mtime))
            sync_fd = os.open(tmp, os.O_RDONLY if POSIX else os.O_RDWR)
            try:
                os.fsync(sync_fd)
            finally:
                os.close(sync_fd)
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                os.replace(tmp, final_path)
                break
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_BACKOFF_SECONDS * 2 ** attempt)
        try:
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            if notice is not None:
                notice()
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def is_junction(path):
    if hasattr(os.path, "isjunction"):
        return os.path.isjunction(path)
    if os.name != "nt":
        return False
    try:
        return os.lstat(path).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


def probe_case_insensitive(directory):
    basename = ".export-probe-" + uuid.uuid4().hex + "-Aa"
    path = os.path.join(directory, basename)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.close(fd)
            return os.path.exists(os.path.join(directory, basename.swapcase()))
        finally:
            os.unlink(path)
    except OSError:
        return True


def folded_stems_on_disk(directory):
    try:
        return {name[:-5].lower(): name[:-5] for name in os.listdir(directory)
                if name.lower().endswith(".json") and not name.startswith(".")
                and os.path.isfile(os.path.join(directory, name))}
    except OSError:
        return {}


def directory_key(directory, fold):
    try:
        st = os.stat(directory)
    except OSError:
        return directory.lower() if fold else directory
    if st.st_ino == 0:
        return directory.lower() if fold else directory
    return (st.st_dev, st.st_ino)


class ExportWriter:
    def __init__(self, root, shield, output, notice=None, notices=None, case_insensitive=None):
        self.root = os.path.abspath(root)
        self.shield = shield
        self.output = output
        self.notice = notice
        self.notices = notices if notices is not None else RefusalNotices(None)
        self.case_insensitive_forced = case_insensitive
        self.case_insensitive = {}
        self.disk_stems = {}
        self.run_stems = {}
        self.root_real = None

    def probe(self, directory):
        key = self.key(directory)
        if key not in self.case_insensitive:
            forced = self.case_insensitive_forced
            self.case_insensitive[key] = forced if forced is not None else probe_case_insensitive(directory)
        return self.case_insensitive[key]

    def key(self, directory):
        if directory == self.root:
            return directory_key(directory, False)
        return directory_key(directory, self.probe(self.root))

    def ensure_root(self, create_parent=False):
        parent = os.path.dirname(self.root)
        if create_parent:
            missing = []
            p = parent
            while not os.path.isdir(p):
                missing.append(p)
                if os.path.dirname(p) == p:
                    break
                p = os.path.dirname(p)
            for p in reversed(missing):
                os.mkdir(p, 0o700)
                restrict_new_directory(p)
        elif not os.path.isdir(parent):
            raise Fatal("--out parent directory does not exist")
        self.ensure_directory(self.root, "export root")
        self.root_real = os.path.realpath(self.root)
        self.probe(self.root)

    def ensure_directory(self, path, label):
        if os.path.islink(path) or is_junction(path):
            raise Fatal("the %s is a symbolic link or junction, which the exporter refuses to write through" % label)
        if not os.path.isdir(path):
            os.mkdir(path, 0o700)
            restrict_new_directory(path)
            return
        if tighten_directory(path):
            self.output.err("export: tightened the %s permissions to 0700" % label)

    def contained(self, path):
        if self.root_real is None:
            return False
        real = os.path.realpath(path)
        if real == self.root_real:
            return True
        try:
            st = os.stat(self.root_real)
        except OSError:
            return False
        if st.st_ino == 0:
            prefix = self.root_real if self.root_real.endswith(os.sep) else self.root_real + os.sep
            return real.startswith(prefix)
        identity = (st.st_dev, st.st_ino)
        current = os.path.dirname(real)
        while True:
            try:
                st = os.stat(current)
                if st.st_ino != 0 and (st.st_dev, st.st_ino) == identity:
                    return True
            except OSError:
                pass
            parent = os.path.dirname(current)
            if parent == current:
                return False
            current = parent

    def organization_dir(self, organization):
        if not organization_admissible(organization):
            self.notices.refuse(refusal_rule(organization))
            return None
        path = os.path.join(self.root, organization)
        if os.path.islink(path) or is_junction(path):
            return None
        if not self.contained(path):
            return None
        self.ensure_directory(path, "organization directory")
        if not self.contained(path):
            return None
        self.probe(path)
        return path

    def serialize(self, document):
        self.shield.inspect(document)
        try:
            text = json.dumps(document, indent=2)
        except (TypeError, ValueError):
            return None
        data = (text + "\n").encode("utf-8")
        self.shield.check_bytes(data)
        return data

    def write_transcript(self, organization, session_id, document, updated_at):
        directory = self.organization_dir(organization)
        if directory is None:
            return None
        if not session_id_admissible(session_id):
            self.notices.refuse(refusal_rule(session_id))
            return None
        final_path = os.path.join(directory, session_id + ".json")
        if not self.contained(final_path):
            return None
        if self.probe(directory):
            folded = session_id.lower()
            key = self.key(directory)
            if key not in self.disk_stems:
                self.disk_stems[key] = folded_stems_on_disk(directory)
            on_disk = self.disk_stems[key]
            this_run = self.run_stems.setdefault(key, {})
            clash = this_run.get(folded, on_disk.get(folded))
            if clash is not None and clash != session_id:
                self.notices.refuse("collision")
                return None
            this_run[folded] = session_id
        data = self.serialize(document)
        if data is None:
            return False
        write_atomic(directory, final_path, data, epoch_seconds(updated_at), notice=self.notice)
        relative = organization + "/" + session_id + ".json"
        return relative, hashlib.sha256(data).hexdigest()

    def serialize_line(self, record):
        self.shield.inspect(record)
        try:
            text = json.dumps(record)
        except (TypeError, ValueError):
            raise Fatal("the run-log record could not be serialized")
        data = (text + "\n").encode("utf-8")
        self.shield.check_bytes(data)
        return data

    def write_sidecar(self, name, data):
        self.shield.check_bytes(data)
        final_path = os.path.join(self.root, name)
        if os.path.islink(self.root) or is_junction(self.root) or not os.path.isdir(self.root) \
                or not self.contained(final_path):
            raise Fatal("the export root moved or became a symbolic link or junction during the run")
        write_atomic(self.root, final_path, data, notice=self.notice)


class Watermark:
    def __init__(self, root):
        self.path = os.path.join(root, WATERMARK_FILE)

    def read(self):
        if not os.path.exists(self.path):
            return None
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            raise Fatal("the watermark file is unreadable; repair or remove it before running again")
        if not isinstance(doc, dict) or doc.get("schemaVersion") != SCHEMA_VERSION:
            raise Fatal("the watermark file carries an unknown schemaVersion")
        moment = parse_rfc3339(doc.get("updated_at_gte"))
        if moment is None or parse_rfc3339(doc.get("last_run_started_at")) is None:
            raise Fatal("the watermark file carries an unreadable timestamp")
        return moment

    def document(self, started):
        return {"schemaVersion": SCHEMA_VERSION, "updated_at_gte": format_rfc3339(started),
                "last_run_started_at": format_rfc3339(started)}


def count_truncated(messages):
    counts = {"tool_use": 0, "tool_result": 0, "text": 0, "unavailable": 0}
    for message in messages:
        if not isinstance(message, dict):
            continue
        provenance = message.get("provenance")
        if isinstance(provenance, dict) and provenance.get("type") == "content_unavailable":
            counts["unavailable"] += 1
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("truncated") is not True:
                continue
            kind = block.get("type")
            if kind == "text":
                text = block.get("text")
                if isinstance(text, str) and (text in VENDOR_MARKERS or VENDOR_NONTEXT_MARKER.fullmatch(text)):
                    continue
                counts["text"] += 1
            elif kind in ("tool_use", "tool_result"):
                counts[kind] += 1
    return counts


def has_truncated_tool_block(messages):
    for message in messages:
        for block in message.get("content", []) if isinstance(message, dict) else []:
            if isinstance(block, dict) and block.get("type") in ("tool_use", "tool_result") \
                    and block.get("truncated") is True:
                return True
    return False


class SessionRecord:
    def __init__(self, session_id, envelope, attempt):
        self.session_id = session_id
        self.envelope = envelope
        self.attempt = attempt
        self.needs_retrieve = False
        self.done = False


class Exporter:
    def __init__(self, options, client, writer, output, now, notices=None):
        self.options = options
        self.client = client
        self.writer = writer
        self.output = output
        self.now = now
        self.notices = notices if notices is not None else RefusalNotices(None)
        self.run_id = str(uuid.uuid4())
        self.started = now()
        self.errors = []
        self.files = []
        self.list_walks = []
        self.sessions = {}
        self.order = []
        self.sessions_written = 0
        self.messages_written = 0
        self.truncated_seen = 0
        self.unavailable_seen = 0
        self.partial = False
        self.fatal = None

    def record(self, entry):
        self.errors.append(entry)
        if entry["message"] != "not_found":
            self.partial = True

    def note(self, text):
        if self.options.verbose:
            self.output.err("export: " + text)

    def walk_pages(self, path, base_query):
        attempts = []
        last_status = None
        for walk_attempt in range(1, MAX_WALK_ATTEMPTS + 1):
            attempt_started = self.client.clock()
            pages = []
            cursors = set()
            cursor = None
            abandoned = False
            while True:
                if pages and self.client.clock() - attempt_started > WALK_DEADLINE_SECONDS:
                    abandoned = True
                    last_status = None
                    self.note("walk attempt %d crossed the 24-hour deadline; restarting" % walk_attempt)
                    break
                query = {}
                if cursor is not None:
                    query["page"] = cursor
                query.update(base_query)
                outcome = self.client.get(path, query)
                if outcome.kind == EXPIRED_CURSOR:
                    abandoned = True
                    last_status = outcome.status
                    self.note("walk attempt %d hit an expired cursor; restarting" % walk_attempt)
                    break
                if outcome.kind != OK:
                    return WalkResult(outcome_message(outcome), attempts + [pages],
                                      status=outcome_status(outcome), outcome=outcome)
                body = outcome.body
                if not isinstance(body, dict) or not isinstance(body.get("data"), list) \
                        or "next_page" not in body or not outcome.request_id:
                    return WalkResult("schema", attempts + [pages])
                pages.append(body)
                following = body["next_page"]
                if following is None:
                    return WalkResult(OK, attempts + [pages], request_id=outcome.request_id)
                if not isinstance(following, str) or not following:
                    return WalkResult("schema", attempts + [pages])
                if following in cursors:
                    return WalkResult("cursor_cycle", attempts + [pages])
                cursors.add(following)
                cursor = following
            if abandoned:
                attempts.append(pages)
        return WalkResult("cursor_expired_exhausted", attempts, status=last_status)

    def list_query(self, bounds):
        query = {"limit": str(LIST_LIMIT)}
        for key in ("updated_at.gte", "created_at.gte", "created_at.lt"):
            if key in bounds:
                query[key] = bounds[key]
        return query

    def list_params(self, bounds):
        params = {"limit": LIST_LIMIT}
        for key in ("created_at.gte", "created_at.lt", "updated_at.gte"):
            if key in bounds:
                params[key] = bounds[key]
        return params

    def list_walk(self, bounds):
        result = self.walk_pages(LIST_PATH, self.list_query(bounds))
        final_index = len(result.attempts) - 1
        restarted = len(result.attempts) > 1
        for index, pages in enumerate(result.attempts):
            for page in pages:
                for row in page["data"]:
                    self.accept_row(row, index)
        if restarted:
            for session_id in self.order:
                record = self.sessions[session_id]
                if not record.done and (result.kind != OK or record.attempt != final_index):
                    record.needs_retrieve = True
                    self.note("a session was listed only by an abandoned walk attempt; carried forward")
        if result.kind == OK:
            self.list_walks.append({"endpoint": LIST_PATH, "params": self.list_params(bounds),
                                    "request_id": result.request_id})
            return True
        self.record(error_entry(None, result.kind, result.status))
        self.partial = True
        return False

    def accept_row(self, row, attempt):
        if not isinstance(row, dict):
            self.record(error_entry(None, "schema", None))
            return
        session_id = row.get("id")
        if not isinstance(session_id, str) or not session_id_admissible(session_id):
            if isinstance(session_id, str):
                self.notices.refuse(refusal_rule(session_id))
            self.record(error_entry(None, "schema", None))
            return
        existing = self.sessions.get(session_id)
        if existing is None:
            self.sessions[session_id] = SessionRecord(session_id, row, attempt)
            self.order.append(session_id)
        elif attempt >= existing.attempt:
            existing.envelope = row
            existing.attempt = attempt

    def messages_path(self, session_id):
        return LIST_PATH + "/" + urllib.parse.quote(session_id, safe="") + "/messages"

    def retrieve_path(self, session_id):
        return LIST_PATH + "/" + urllib.parse.quote(session_id, safe="")

    def messages_query(self, cap):
        return {"order": "asc", "limit": str(MESSAGES_LIMIT),
                "tool_use_input_max_bytes": str(cap), "tool_result_max_bytes": str(cap)}

    def messages_params(self, cap):
        return {"order": "asc", "limit": MESSAGES_LIMIT,
                "tool_use_input_max_bytes": cap, "tool_result_max_bytes": cap}

    def walk_messages(self, session_id, cap):
        path = self.messages_path(session_id)
        attempt = 0
        waited = 0.0
        while True:
            attempt += 1
            result = self.walk_pages(path, self.messages_query(cap))
            if result.kind != NOT_FOUND:
                return result
            if attempt == 1:
                retrieved = self.client.get(self.retrieve_path(session_id), {})
                if retrieved.kind == NOT_FOUND:
                    return WalkResult("not_found_confirmed", status=404)
                if retrieved.kind != OK:
                    return WalkResult(outcome_message(retrieved), status=outcome_status(retrieved),
                                      outcome=retrieved)
            if attempt >= MAX_ATTEMPTS:
                return WalkResult("unclassified", status=404)
            delay = self.client.backoff(attempt)
            if not self.client.within_budget(delay, waited):
                return WalkResult("unclassified", status=404)
            waited += delay
            self.client.sleep(delay)

    def merge_messages(self, pages):
        merged = []
        by_id = {}
        for page in pages:
            for message in page["data"]:
                if not isinstance(message, dict) or not isinstance(message.get("id"), str) or not message["id"]:
                    return None
                message_id = message["id"]
                if message_id in by_id:
                    if by_id[message_id] == message:
                        continue
                    return None
                by_id[message_id] = message
                merged.append(message)
        return merged

    def validate_envelope(self, envelope, session_id):
        if not isinstance(envelope, dict) or envelope.get("id") != session_id:
            return None
        organization = envelope.get("organization_uuid")
        if not isinstance(organization, str) or not organization_admissible(organization):
            if isinstance(organization, str):
                self.notices.refuse(refusal_rule(organization))
            return None
        updated_at = parse_rfc3339(envelope.get("updated_at"))
        if updated_at is None:
            return None
        return organization, updated_at

    def process_session(self, record):
        session_id = record.session_id
        envelope = record.envelope
        if record.needs_retrieve:
            retrieved = self.client.get(self.retrieve_path(session_id), {})
            if retrieved.kind == NOT_FOUND:
                self.record(error_entry(session_id, "not_found", 404))
                return
            if retrieved.kind != OK:
                self.fail_session(session_id, retrieved)
                return
            envelope = retrieved.body
        identity = self.validate_envelope(envelope, session_id)
        if identity is None:
            self.record(error_entry(session_id, "schema", None))
            return
        organization, updated_at = identity
        cap = self.options.max_bytes
        result = self.walk_messages(session_id, cap)
        if result.kind == "not_found_confirmed":
            self.record(error_entry(session_id, "not_found", 404))
            return
        if result.kind != OK:
            self.record(error_entry(session_id, result.kind, result.status))
            return
        messages = self.merge_messages(result.pages)
        if messages is None:
            self.record(error_entry(session_id, "schema", None))
            return
        request_ids = [result.request_id]
        if cap != -1 and has_truncated_tool_block(messages):
            self.note("refetching a session whose tool block was truncated under the finite cap")
            refetch = self.walk_messages(session_id, -1)
            if refetch.kind == "not_found_confirmed":
                self.record(error_entry(session_id, "not_found", 404))
                return
            if refetch.kind != OK:
                self.record(error_entry(session_id, refetch.kind, refetch.status))
                return
            messages = self.merge_messages(refetch.pages)
            if messages is None:
                self.record(error_entry(session_id, "schema", None))
                return
            request_ids.append(refetch.request_id)
            cap = -1
        document = {
            "schemaVersion": SCHEMA_VERSION,
            "session": envelope,
            "messages": messages,
            "export": {
                "exported_at": format_rfc3339(self.now()),
                "exporter": EXPORTER,
                "run_id": self.run_id,
                "endpoint": LIST_PATH + "/" + session_id + "/messages",
                "params": self.messages_params(cap),
                "tool_use_input_max_bytes": cap,
                "tool_result_max_bytes": cap,
                "request_ids": request_ids,
                "complete": True,
            },
        }
        written = self.writer.write_transcript(organization, session_id, document, updated_at)
        if written is None:
            self.record(error_entry(session_id, "schema", None))
            return
        if written is False:
            self.record(error_entry(session_id, "serialization", None))
            return
        relative, digest = written
        self.files.append({"path": relative, "sha256": digest})
        counts = count_truncated(messages)
        self.sessions_written += 1
        self.messages_written += len(messages)
        self.truncated_seen += counts["tool_use"] + counts["tool_result"] + counts["text"]
        self.unavailable_seen += counts["unavailable"]
        self.note("wrote %s (%d messages)" % (session_id, len(messages)))

    def fail_session(self, session_id, outcome):
        self.record(error_entry(session_id, outcome_message(outcome), outcome_status(outcome)))

    def process_pending(self):
        for session_id in list(self.order):
            record = self.sessions[session_id]
            if record.done:
                continue
            record.done = True
            try:
                self.process_session(record)
            except KeyReflected:
                raise
            except Fatal:
                self.record(error_entry(session_id, "unclassified", None))
                raise
            except Exception as exc:
                self.client.shield.inspect("%s: %s" % (type(exc).__name__, exc))
                self.note("unexpected failure on a session: %s" % type(exc).__name__)
                self.record(error_entry(session_id, "unclassified", None))

    def run_log_record(self, finished):
        listed = len(self.order)
        return {
            "run_id": self.run_id,
            "started": format_rfc3339(self.started),
            "finished": format_rfc3339(finished),
            "list_walks": self.list_walks,
            "sessions_listed": listed,
            "sessions_written": self.sessions_written,
            "messages_written": self.messages_written,
            "truncated_blocks_seen": self.truncated_seen,
            "unavailable_turns_seen": self.unavailable_seen,
            "files": self.files,
            "errors": self.errors,
        }

    def append_run_log(self):
        record = self.run_log_record(self.now())
        if tuple(record) != RUN_LOG_KEYS:
            raise Fatal("the run-log record does not carry the closed key set")
        line = self.writer.serialize_line(record)
        path = os.path.join(self.writer.root, RUN_LOG_FILE)
        existing = b""
        if os.path.exists(path):
            with open(path, "rb") as fh:
                existing = fh.read()
            if existing and not existing.endswith(b"\n"):
                existing += b"\n"
        self.writer.write_sidecar(RUN_LOG_FILE, existing + line)

    def execute(self):
        options = self.options
        watermark = Watermark(self.writer.root)
        stored = watermark.read() if os.path.isdir(self.writer.root) else None
        backfill = options.until is not None
        if options.since is not None and stored is not None and not backfill:
            if options.since < stored:
                backfill = True
            elif options.since > stored:
                raise Fatal("--since is later than the stored watermark; drop --since for an "
                            "incremental run or pass --until for a bounded backfill")
        if backfill:
            lower = options.since
        elif stored is not None:
            lower = stored - timedelta(minutes=options.overlap_minutes)
        elif options.since is not None:
            lower = options.since
        else:
            raise Fatal("no watermark exists yet, so --since is required for the first run")
        if options.until is not None:
            bounds = {"created_at.gte": format_rfc3339(lower), "created_at.lt": format_rfc3339(options.until)}
        else:
            bounds = {"updated_at.gte": format_rfc3339(lower)}
        if options.dry_run:
            self.list_walk(bounds)
            self.output.err("export: dry run listed %d session(s); nothing written" % len(self.order))
            return 1 if self.partial else 0
        self.writer.ensure_root(options.create_parent)
        try:
            self.list_walk(bounds)
            self.process_pending()
            if options.reconcile_days is not None:
                since = self.started - timedelta(days=options.reconcile_days)
                self.list_walk({"updated_at.gte": format_rfc3339(since)})
                self.process_pending()
        except Fatal as err:
            self.fatal = err
            if err.entry is not None:
                self.errors.append(err.entry)
            for session_id in self.order:
                record = self.sessions[session_id]
                if not record.done:
                    record.done = True
                    self.record(error_entry(session_id, "unclassified", None))
            self.partial = True
        advanced = False
        if not backfill and not self.partial and self.fatal is None:
            self.writer.write_sidecar(WATERMARK_FILE,
                                      self.writer.serialize(watermark.document(self.started)))
            advanced = True
        self.append_run_log()
        if self.fatal is not None:
            self.output.err("export: " + self.fatal.message)
            return 2
        if backfill:
            state = "not written (bounded backfill)"
        elif advanced:
            state = "advanced"
        else:
            state = "preserved"
        self.output.err("export: listed %d, written %d, errors %d, watermark %s" %
                        (len(self.order), self.sessions_written, len(self.errors), state))
        return 1 if self.partial else 0


class ShapeProfiler:
    def __init__(self, root):
        self.root = root
        self.fields = {}
        self.enums = {"provenance.type": set(), "provenance.reason": set(), "role": set(),
                      "content.type": set(), "product_surface": set(), "errors.class": set(),
                      "errors.message": set()}
        self.enum_other = {}
        self.name_other = {}
        self.markers = set()
        self.truncated = {"tool_use": 0, "tool_result": 0, "text": 0}
        self.histogram = {}
        self.sessions = 0
        self.organizations = 0
        self.unreadable = 0
        self.complete = 0
        self.incomplete = 0
        self.transcript_request_ids = 0
        self.run_log = {"records": 0, "list_walks": 0, "list_request_ids": 0, "files": 0,
                        "errors": 0, "unreadable": 0}
        self.watermark = False

    def observe(self, kind, value):
        if not isinstance(value, dict):
            return
        bucket = self.fields.setdefault(kind, {})
        for name, item in value.items():
            if name in PROFILE_NAME_ALLOWLIST or (len(name) <= 32 and PROFILE_NAME_RE.fullmatch(name)):
                bucket.setdefault(name, set()).add(json_type(item))
            else:
                self.name_other[kind] = self.name_other.get(kind, 0) + 1

    def enum(self, name, value):
        if value is None or (isinstance(value, str) and PROFILE_ENUM_RE.fullmatch(value)):
            self.enums[name].add(value)
            return
        self.enum_other[name] = self.enum_other.get(name, 0) + 1

    def observe_message(self, message):
        self.observe("message", message)
        if not isinstance(message, dict):
            return
        self.enum("role", message.get("role"))
        provenance = message.get("provenance")
        if isinstance(provenance, dict):
            self.observe("provenance", provenance)
            self.enum("provenance.type", provenance.get("type"))
            if "reason" in provenance:
                self.enum("provenance.reason", provenance.get("reason"))
        content = message.get("content")
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            self.enum("content.type", kind)
            label = "content_block.other"
            if isinstance(kind, str) and PROFILE_ENUM_RE.fullmatch(kind):
                label = "content_block." + kind
            self.observe(label, block)
            if kind == "tool_result" and isinstance(block.get("content"), list):
                for entry in block["content"]:
                    self.observe("tool_result_entry", entry)
            if block.get("truncated") is not True:
                continue
            if kind == "text":
                text = block.get("text")
                if isinstance(text, str) and (text in VENDOR_MARKERS or VENDOR_NONTEXT_MARKER.fullmatch(text)):
                    self.markers.add(text)
                else:
                    self.truncated["text"] += 1
            elif kind in ("tool_use", "tool_result"):
                self.truncated[kind] += 1

    def observe_transcript(self, document):
        self.observe("document", document)
        session = document.get("session")
        self.observe("session", session)
        if isinstance(session, dict):
            self.observe("user", session.get("user"))
            self.enum("product_surface", session.get("product_surface"))
        messages = document.get("messages")
        count = len(messages) if isinstance(messages, list) else 0
        self.histogram[count] = self.histogram.get(count, 0) + 1
        if isinstance(messages, list):
            for message in messages:
                self.observe_message(message)
        export = document.get("export")
        self.observe("export", export)
        if isinstance(export, dict):
            self.observe("export.params", export.get("params"))
            if export.get("complete") is True:
                self.complete += 1
            else:
                self.incomplete += 1
            request_ids = export.get("request_ids")
            if isinstance(request_ids, list):
                self.transcript_request_ids += len(request_ids)

    def observe_run_log(self, path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except OSError:
            self.run_log["unreadable"] += 1
            return
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                self.run_log["unreadable"] += 1
                continue
            self.run_log["records"] += 1
            self.observe("run_log", record)
            if not isinstance(record, dict):
                continue
            walks = record.get("list_walks")
            if isinstance(walks, list):
                self.run_log["list_walks"] += len(walks)
                for walk in walks:
                    self.observe("run_log.list_walks", walk)
                    if isinstance(walk, dict):
                        self.observe("run_log.list_walks.params", walk.get("params"))
                        if walk.get("request_id"):
                            self.run_log["list_request_ids"] += 1
            files = record.get("files")
            if isinstance(files, list):
                self.run_log["files"] += len(files)
                for entry in files:
                    self.observe("run_log.files", entry)
            errors = record.get("errors")
            if isinstance(errors, list):
                self.run_log["errors"] += len(errors)
                for entry in errors:
                    self.observe("run_log.errors", entry)
                    if isinstance(entry, dict):
                        self.enum("errors.class", entry.get("class"))
                        self.enum("errors.message", entry.get("message"))

    def scan(self):
        for name in sorted(os.listdir(self.root)):
            path = os.path.join(self.root, name)
            if name == RUN_LOG_FILE:
                self.observe_run_log(path)
                continue
            if name == WATERMARK_FILE:
                self.watermark = True
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        self.observe("watermark", json.load(fh))
                except (OSError, ValueError):
                    self.unreadable += 1
                continue
            if name.startswith(".") or not os.path.isdir(path) or os.path.islink(path):
                continue
            seen = False
            for filename in sorted(os.listdir(path)):
                if filename.startswith(".") or not filename.endswith(".json"):
                    continue
                file_path = os.path.join(path, filename)
                if not os.path.isfile(file_path):
                    continue
                seen = True
                try:
                    with open(file_path, "r", encoding="utf-8") as fh:
                        document = json.load(fh)
                except (OSError, ValueError):
                    self.unreadable += 1
                    continue
                if not isinstance(document, dict):
                    self.unreadable += 1
                    continue
                self.sessions += 1
                self.observe_transcript(document)
            if seen:
                self.organizations += 1

    def report(self):
        fields = {}
        for kind in sorted(self.fields):
            fields[kind] = {name: sorted(types) for name, types in sorted(self.fields[kind].items())}
        enums = {}
        for name in sorted(self.enums):
            enums[name] = sorted(self.enums[name], key=lambda v: (v is None, str(v)))
        return {
            "schemaVersion": SCHEMA_VERSION,
            "exporter": EXPORTER,
            "organizations": self.organizations,
            "sessions": self.sessions,
            "unreadable_files": self.unreadable,
            "watermark_present": self.watermark,
            "fields": fields,
            "enums": enums,
            "enum_values_outside_grammar": {k: v for k, v in sorted(self.enum_other.items())},
            "field_names_outside_grammar": {k: v for k, v in sorted(self.name_other.items())},
            "truncation_markers": sorted(self.markers),
            "truncated": dict(self.truncated),
            "messages_per_session": {str(k): v for k, v in sorted(self.histogram.items())},
            "transcripts": {"complete": self.complete, "incomplete": self.incomplete,
                            "request_ids": self.transcript_request_ids},
            "run_log": dict(self.run_log),
        }


def assert_profile_safe(value):
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if item in VENDOR_MARKERS or VENDOR_NONTEXT_MARKER.fullmatch(item):
                continue
            if len(item.encode("utf-8")) > PROFILE_MAX_STRING_BYTES:
                raise ProfileRefused()
            if PROFILE_IDENTIFIER_RE.search(item) or PROFILE_UUID_RE.search(item):
                raise ProfileRefused()
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def run_profile(root, shield, output):
    if not os.path.isdir(root):
        raise Fatal("--profile requires an existing directory")
    if not os.access(root, os.R_OK | os.X_OK):
        raise Fatal("--profile requires a readable directory")
    profiler = ShapeProfiler(root)
    profiler.scan()
    report = profiler.report()
    shield.inspect(report)
    text = json.dumps(report, indent=2, sort_keys=True)
    serialized = json.loads(text)
    try:
        assert_profile_safe(serialized)
    except ProfileRefused:
        return 2
    data = (text + "\n").encode("utf-8")
    shield.check_bytes(data)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()
    return 0


class Options:
    def __init__(self, out, since, until, overlap_minutes, reconcile_days, max_bytes,
                 max_wait_seconds, base_url, dry_run, verbose, create_parent=False):
        self.out = out
        self.create_parent = create_parent
        self.since = since
        self.until = until
        self.overlap_minutes = overlap_minutes
        self.reconcile_days = reconcile_days
        self.max_bytes = max_bytes
        self.max_wait_seconds = max_wait_seconds
        self.base_url = base_url
        self.dry_run = dry_run
        self.verbose = verbose


def windows_absolute(path):
    return ntpath.isabs(path) and ntpath.splitdrive(path)[0] != ""


def absolute_root(path):
    return windows_absolute(path) if os.name == "nt" else os.path.isabs(path)


def root_variable(name):
    value = os.environ.get(name)
    if value is None:
        return None
    if value == "":
        raise Fatal("$%s is set but empty; an export root variable must be a non-empty absolute path" % name)
    if not absolute_root(value):
        raise Fatal("$%s must be an absolute path; a relative value is never resolved against the working directory" % name)
    return value


def default_root():
    explicit = root_variable("SKARN_COMPLIANCE_EXPORT_DIR")
    if explicit is not None:
        return explicit, False
    if os.name == "nt":
        local = root_variable("LOCALAPPDATA")
        if local is None:
            raise Fatal("$LOCALAPPDATA is not set, so no default export root exists; set it, pass --out, or set $SKARN_COMPLIANCE_EXPORT_DIR")
        return os.path.join(local, "skarn", "compliance-export"), True
    data_home = root_variable("XDG_DATA_HOME")
    if data_home is None:
        data_home = os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(data_home, "skarn", "compliance-export"), True


def build_parser():
    parser = argparse.ArgumentParser(
        prog="export.py",
        description="Export Claude Enterprise local session transcripts from the Anthropic "
                    "Compliance API into the skarn compliance export layout. The access key is "
                    "read from $ANTHROPIC_COMPLIANCE_ACCESS_KEY and from nowhere else.")
    parser.add_argument("--out", help="export root (default: $SKARN_COMPLIANCE_EXPORT_DIR; else "
                                      "$XDG_DATA_HOME/skarn/compliance-export/ on Linux and macOS, "
                                      "%%LOCALAPPDATA%%\\skarn\\compliance-export on Windows)")
    parser.add_argument("--since", help="RFC 3339 lower bound; required on the first run")
    parser.add_argument("--until", help="RFC 3339 upper bound; makes the run a bounded backfill "
                                        "that never writes the watermark; requires --since")
    parser.add_argument("--overlap-minutes", type=int, help="minutes re-walked before the stored "
                                                            "watermark (default 10)")
    parser.add_argument("--reconcile-days", type=int, help="run a second, widened list walk over "
                                                           "the last N days after the incremental one")
    parser.add_argument("--max-bytes", type=int, help="tool_use_input_max_bytes and "
                                                      "tool_result_max_bytes; -1 is the server maximum (default -1)")
    parser.add_argument("--max-wait-seconds", type=int, help="largest single wait and total wait "
                                                             "budget honored per request (default 300)")
    parser.add_argument("--base-url", help="https://api.anthropic.com (default) or a loopback "
                                           "http origin for tests")
    parser.add_argument("--dry-run", action="store_true", help="list only; fetch no messages, "
                                                               "write nothing")
    parser.add_argument("--verbose", action="store_true", help="print one line per session")
    parser.add_argument("--self-test", nargs="?", const=DEFAULT_CORPUS, metavar="CORPUS",
                        help="replay the recorded scenario corpus offline and check every oracle")
    parser.add_argument("--profile", metavar="ROOT", help="print a content-free JSON shape report "
                                                           "over an existing export root")
    return parser


def parse_timestamp(flag, text):
    moment = parse_rfc3339(text)
    if moment is None:
        raise Fatal("%s must be an RFC 3339 timestamp with an explicit offset" % flag)
    return moment


def build_options(args):
    if args.max_bytes is not None and (args.max_bytes == 0 or args.max_bytes < -1):
        raise Fatal("--max-bytes must be -1 or an integer of 1 or more")
    if args.overlap_minutes is not None and args.overlap_minutes < 0:
        raise Fatal("--overlap-minutes must be an integer of 0 or more")
    if args.reconcile_days is not None and args.reconcile_days < 1:
        raise Fatal("--reconcile-days must be an integer of 1 or more")
    if args.max_wait_seconds is not None and args.max_wait_seconds < 0:
        raise Fatal("--max-wait-seconds must be an integer of 0 or more")
    since = parse_timestamp("--since", args.since) if args.since is not None else None
    until = parse_timestamp("--until", args.until) if args.until is not None else None
    if until is not None and since is None:
        raise Fatal("--until requires --since, because a backfill's lower bound is always --since")
    if until is not None and until <= since:
        raise Fatal("--until must be later than --since")
    base_url = validate_base_url(args.base_url if args.base_url is not None else CANONICAL_BASE_URL)
    create_parent = False
    if args.out is not None:
        out = args.out
        if not os.path.isdir(os.path.dirname(os.path.abspath(out))):
            raise Fatal("--out parent directory does not exist")
    else:
        out, implicit = default_root()
        parent = os.path.dirname(os.path.abspath(out))
        if implicit:
            create_parent = True
        elif not os.path.isdir(parent):
            raise Fatal("the parent of $SKARN_COMPLIANCE_EXPORT_DIR does not exist")
    return Options(
        out=out, since=since, until=until,
        overlap_minutes=DEFAULT_OVERLAP_MINUTES if args.overlap_minutes is None else args.overlap_minutes,
        reconcile_days=args.reconcile_days,
        max_bytes=DEFAULT_MAX_BYTES if args.max_bytes is None else args.max_bytes,
        max_wait_seconds=DEFAULT_MAX_WAIT_SECONDS if args.max_wait_seconds is None else args.max_wait_seconds,
        base_url=base_url, dry_run=args.dry_run, verbose=args.verbose, create_parent=create_parent)


EXPORT_FLAGS = ("out", "since", "until", "overlap_minutes", "reconcile_days", "max_bytes",
                "max_wait_seconds", "base_url", "dry_run", "verbose")


def export_flags_given(args):
    given = []
    for name in EXPORT_FLAGS:
        value = getattr(args, name)
        if value is not None and value is not False:
            given.append(name)
    return given


class RealClock:
    def __init__(self):
        self.clock = time.monotonic
        self.sleep = time.sleep
        self.now = lambda: datetime.now(timezone.utc)


def run_export(options, key, shield, output, clock, transport_factory):
    transport = transport_factory(options.base_url, REQUEST_TIMEOUT_SECONDS)
    client = Client(transport, key, shield, clock.clock, clock.sleep, clock.now,
                    options.max_wait_seconds, output)
    notice = DirectoryFlushNotice(output)
    notices = RefusalNotices(output)
    writer = ExportWriter(options.out, shield, output, notice=notice, notices=notices)
    exporter = Exporter(options, client, writer, output, clock.now, notices=notices)
    return exporter.execute(), exporter, transport


class ScenarioClock:
    def __init__(self):
        self.moment = 1000.0
        self.wall = datetime.now(timezone.utc)

    def clock(self):
        self.moment += 0.001
        return self.moment

    def sleep(self, seconds):
        self.moment += max(0.0, float(seconds))
        self.wall += timedelta(seconds=max(0.0, float(seconds)))

    def now(self):
        return self.wall


def scenario_cap(manifest):
    for route in manifest["routes"]:
        value = route["query"].get("tool_use_input_max_bytes")
        if isinstance(value, str) and route["path"].endswith("/messages"):
            return int(value)
    return DEFAULT_MAX_BYTES


def run_scenario(corpus, name, workdir, shield):
    scenario_dir = os.path.join(corpus, name)
    with open(os.path.join(scenario_dir, "routes.json"), "r", encoding="utf-8") as fh:
        manifest = json.load(fh)
    shield.inspect(manifest)
    transport = ReplayTransport.from_dir(scenario_dir)
    options = Options(out=os.path.join(workdir, name), since=parse_rfc3339(SELF_TEST_SINCE), until=None,
                      overlap_minutes=DEFAULT_OVERLAP_MINUTES, reconcile_days=None,
                      max_bytes=scenario_cap(manifest), max_wait_seconds=DEFAULT_MAX_WAIT_SECONDS,
                      base_url="http://127.0.0.1:1", dry_run=False, verbose=False)
    clock = ScenarioClock()
    quiet = Output(shield)
    quiet.err = lambda text: None
    code, exporter, _ = run_export(options, SELF_TEST_KEY, shield, quiet, clock,
                                   lambda base, timeout: transport)
    expect = manifest["expect"]
    problems = []
    if code != expect["exit"]:
        problems.append("exit %d != %d" % (code, expect["exit"]))
    if exporter.sessions_written != expect["files_written"]:
        problems.append("files_written %d != %d" % (exporter.sessions_written, expect["files_written"]))
    if (not exporter.partial) != expect["complete"]:
        problems.append("complete %s != %s" % (not exporter.partial, expect["complete"]))
    if len(exporter.errors) != expect["errors"]:
        problems.append("errors %d != %d" % (len(exporter.errors), expect["errors"]))
    advanced = os.path.exists(os.path.join(options.out, WATERMARK_FILE))
    if advanced != expect["watermark_advanced"]:
        problems.append("watermark_advanced %s != %s" % (advanced, expect["watermark_advanced"]))
    for session_id, want in expect["messages_requests"].items():
        path = LIST_PATH + "/" + session_id + "/messages"
        got = sum(1 for request in transport.requests if request["path"] == path)
        if got != want:
            problems.append("messages_requests[%s] %d != %d" % (session_id, got, want))
    for entry in exporter.errors:
        if entry["message"] not in ERROR_CLASS:
            problems.append("error message outside the vocabulary")
    if "final_export" in expect:
        with open(os.path.join(scenario_dir, expect["final_export"]), "r", encoding="utf-8") as fh:
            final = json.load(fh)["data"]
        for entry in exporter.files:
            with open(os.path.join(options.out, entry["path"]), "r", encoding="utf-8") as fh:
                written = json.load(fh)
            if written["messages"] != final:
                problems.append("final_export differs from the written transcript")
    return problems


def run_self_test(corpus, output, shield):
    shield.inspect([corpus, os.path.abspath(corpus), list(SCENARIOS), tempfile.gettempdir(), SELF_TEST_PREFIX])
    if not os.path.isdir(corpus):
        output.err(CORPUS_ABSENT)
        return 2
    missing = [name for name in SCENARIOS if not os.path.isfile(os.path.join(corpus, name, "routes.json"))]
    if missing:
        output.err("self-test: corpus is missing scenario(s): " + ", ".join(missing))
        return 1
    workdir = tempfile.mkdtemp(prefix=SELF_TEST_PREFIX)
    shield.inspect(workdir)
    failed = 0
    lines = []
    try:
        for name in SCENARIOS:
            problems = run_scenario(corpus, name, workdir, shield)
            if problems:
                failed += 1
                lines.append("self-test FAIL: %s: %s" % (name, "; ".join(problems)))
            else:
                lines.append("self-test: %s matches its recorded oracle" % name)
    finally:
        for base, dirs, files in os.walk(workdir, topdown=False):
            for filename in files:
                os.unlink(os.path.join(base, filename))
            for dirname in dirs:
                os.rmdir(os.path.join(base, dirname))
        os.rmdir(workdir)
    shield.inspect(lines)
    for line in lines:
        output.out(line)
    if failed:
        output.out("self-test FAIL: %d of %d scenarios differ from their oracle" % (failed, len(SCENARIOS)))
        return 1
    output.out("self-test: %d scenarios passed" % len(SCENARIOS))
    return 0


class ShieldHolder:
    def __init__(self):
        self.shield = KeyShield("")


def parse_arguments(argv, shield):
    parser = build_parser()
    captured_out, captured_err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(captured_out), contextlib.redirect_stderr(captured_err):
            return parser.parse_args(argv)
    except SystemExit as exc:
        for stream, text in ((sys.stdout, captured_out.getvalue()), (sys.stderr, captured_err.getvalue())):
            if text:
                shield.inspect(text)
                shield.check_bytes(text.encode("utf-8"))
                stream.write(text)
                stream.flush()
        raise ParserExit(exc.code if isinstance(exc.code, int) else 2)


def execute(argv, holder, clock, transport_factory):
    raw_key = os.environ.get(KEY_ENV)
    holder.shield = KeyShield(raw_key or "")
    output = Output(holder.shield)
    args = parse_arguments(argv, holder.shield)
    if args.profile is not None and args.self_test is not None:
        raise Fatal("--profile and --self-test are mutually exclusive")
    if args.profile is not None:
        given = export_flags_given(args)
        if given:
            raise Fatal("--profile cannot be combined with an export flag (--%s)" % given[0].replace("_", "-"))
        return run_profile(args.profile, holder.shield, output)
    if args.self_test is not None:
        given = export_flags_given(args)
        if given:
            raise Fatal("--self-test cannot be combined with an export flag (--%s)" % given[0].replace("_", "-"))
        holder.shield = KeyShield([SELF_TEST_KEY, raw_key or ""])
        return run_self_test(args.self_test, Output(holder.shield), holder.shield)
    options = build_options(args)
    if raw_key is None:
        raise Fatal("$%s is not set; the access key is read from that variable and nowhere else" % KEY_ENV)
    if not KEY_ADMISSION.fullmatch(raw_key):
        raise Fatal("$%s does not satisfy this exporter's acceptance rule (%s)" % (KEY_ENV, KEY_ADMISSION_TEXT))
    holder.shield.inspect([options.out, os.path.abspath(options.out), options.base_url, list(REQUEST_VOCABULARY)])
    code, _, _ = run_export(options, raw_key, holder.shield, output, clock, transport_factory)
    return code


def refuse():
    sys.stderr.write(GENERIC_FAILURE + "\n")
    sys.stderr.flush()
    return 2


def reconfigure_streams():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")


def main(argv=None, clock=None, transport_factory=None):
    reconfigure_streams()
    holder = ShieldHolder()
    clock = clock or RealClock()
    transport_factory = transport_factory or Transport
    try:
        return execute(argv, holder, clock, transport_factory)
    except KeyReflected:
        return refuse()
    except ParserExit as err:
        return err.code
    except Fatal as err:
        try:
            Output(holder.shield).err("export: " + err.message)
        except KeyReflected:
            return refuse()
        return 2
    except SystemExit:
        raise
    except Exception as err:
        text = type(err).__name__
        if isinstance(err, OSError) and err.strerror:
            text += ": " + err.strerror
        if holder.shield.hit_text(text):
            return refuse()
        sys.stderr.write("export: unexpected failure: " + text + "\n")
        sys.stderr.flush()
        return 2


if __name__ == "__main__":
    sys.exit(main())
