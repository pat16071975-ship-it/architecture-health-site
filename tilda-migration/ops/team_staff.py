#!/usr/bin/env python3
"""Install or roll back the approved Besedina profile and certificate gallery."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import fcntl
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import signal
import socket
import time
import urllib.error
import ssl
import stat
import subprocess
import sys
import tempfile
import urllib.request
import zipfile


ARCHIVE_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
ORIGIN = "https://azmednsk.ru"
HASHES = {'index.html': {'old': '149badcd3974ab04ebfd2a24036b57000a753d9e17bc339bd99ba36ad77bcf5c', 'new': '8596557b38074b953a7b83b9db29c47ed78bfdb27875352b23a949f5dfb807a5'}, 'photos/kontonistova-sofia.webp': {'old': None, 'new': '809bbb57b5cab701fd1a314ee612b7f2640c3e9d886fd69e91e4a49124d0fda8'}}
HTML_PATHS = frozenset(("index.html",))
ALLOWED_PATHS = frozenset(HASHES)
ASSET_PATHS = ALLOWED_PATHS - HTML_PATHS
REQUIRED_NEIGHBORS = ("index.html", "team/index.html", "sitemap.xml")
MAX_FILE = 20 * 1024 * 1024
MAX_PACKAGE = 64 * 1024 * 1024
MAX_NEIGHBOR_BYTES = 2 * 1024 * 1024 * 1024
MAX_NEIGHBOR_FILES = 50000
HEX = re.compile(r"[a-f0-9]{64}\Z")


class DeployError(RuntimeError):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DeployError("Повторяющийся ключ JSON: " + key)
        result[key] = value
    return result


def parse_json(data):
    return json.loads(data, object_pairs_hook=unique_object)


@dataclass(frozen=True)
class Bundle:
    hashes: dict
    files: dict


def retry_dns(read):
    for attempt in range(4):
        try:
            return read()
        except urllib.error.URLError as exc:
            if not isinstance(exc.reason, socket.gaierror) or exc.reason.errno != socket.EAI_AGAIN or attempt == 3:
                raise
            time.sleep((2, 5, 10)[attempt])


def fetch_live(path):
    try:
        return retry_dns(lambda: fetch_public(path))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def load_bundle(_):
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(PAYLOAD))) as archive:
        files = {name: archive.read(name) for name in ALLOWED_PATHS}
    if any(sha(value) != HASHES[name]["new"] for name, value in files.items()):
        raise DeployError("Ошибка проверки комплекта")
    return Bundle(HASHES, files)

@dataclass(frozen=True)
class Directive:
    words: tuple
    children: tuple | None = None


def nginx_tokens(text):
    result, word = [], []
    i, quote = 0, None
    while i < len(text):
        char = text[i]
        if char == "$" and text[i:i + 2] == "${":
            end = text.find("}", i + 2)
            if end < 0 or not re.fullmatch(r"[A-Za-z0-9_]+", text[i + 2:end]):
                raise DeployError("Некорректная braced variable nginx")
            word.append(text[i:end + 1])
            i = end + 1
            continue
        if char == "\\":
            if i + 1 >= len(text):
                raise DeployError("Оборванная escape-последовательность nginx")
            following = text[i + 1]
            # Preserve regex escapes; only unescape whitespace and quoted delimiters.
            if following.isspace() or following in "\\\"'{};#":
                word.append(following)
            else:
                word.extend((char, following))
            i += 2
            continue
        if quote:
            if char == quote:
                quote = None
            else:
                word.append(char)
        elif char in "\"'":
            quote = char
        elif char == "#":
            if word:
                result.append("".join(word))
                word = []
            stop = text.find("\n", i)
            i = len(text) if stop < 0 else stop
            continue
        elif char.isspace() or char in "{};":
            if word:
                result.append("".join(word))
                word = []
            if char in "{};":
                result.append(char)
        else:
            word.append(char)
        i += 1
    if quote:
        raise DeployError("Незакрытая строка nginx")
    if word:
        result.append("".join(word))
    return result


def nginx_parse(text):
    tokens = nginx_tokens(text)
    index = 0

    def block(nested=False):
        nonlocal index
        nodes, words = [], []
        while index < len(tokens):
            token = tokens[index]
            index += 1
            if token == "}":
                if not nested or words:
                    raise DeployError("Неоднозначная структура nginx")
                return tuple(nodes)
            if token == ";":
                if not words:
                    raise DeployError("Пустая директива nginx")
                nodes.append(Directive(tuple(words)))
                words = []
            elif token == "{":
                if not words:
                    raise DeployError("Блок nginx без имени")
                nodes.append(Directive(tuple(words), block(True)))
                words = []
            else:
                words.append(token)
        if nested or words:
            raise DeployError("Незавершённая структура nginx")
        return tuple(nodes)

    return block()


def nginx_expanded(dump):
    markers = list(re.finditer(r"^# configuration file (.+):\s*$", dump, re.M))
    if not markers:
        return nginx_parse(dump)
    files = {}
    order = []
    for position, marker in enumerate(markers):
        name = marker.group(1)
        if name in files or not name.startswith("/"):
            raise DeployError("Повторяющийся или относительный источник nginx -T")
        end = markers[position + 1].start() if position + 1 < len(markers) else len(dump)
        files[name] = nginx_parse(dump[marker.end():end])
        order.append(name)
    prefix = str(PurePosixPath(order[0]).parent)

    def expand(nodes, stack):
        if len(stack) > 30:
            raise DeployError("Слишком глубокие include nginx")
        result = []
        for node in nodes:
            if node.words[0] == "include":
                if len(node.words) != 2 or node.children is not None or "$" in node.words[1]:
                    raise DeployError("Неподдерживаемый include nginx")
                pattern = node.words[1]
                if not pattern.startswith("/"):
                    pattern = prefix + "/" + pattern
                matches = sorted(name for name in files if fnmatch.fnmatchcase(name, pattern))
                if not matches and not any(c in pattern for c in "*?["):
                    raise DeployError("nginx -T не содержит include: " + pattern)
                for name in matches:
                    if name in stack:
                        raise DeployError("Циклический include nginx")
                    result.extend(expand(files[name], stack + (name,)))
            else:
                children = expand(node.children, stack) if node.children is not None else None
                result.append(Directive(node.words, children))
        return tuple(result)

    return expand(files[order[0]], (order[0],))


def public_path(name):
    path = "/team/" + name
    return path[:-len("index.html")] if name in HTML_PATHS else path


def location_applies(words, paths):
    args = words[1:]
    if len(args) == 1:
        return any(p.startswith(args[0]) for p in paths)
    if len(args) != 2:
        raise DeployError("Неоднозначная location nginx")
    modifier, pattern = args
    if modifier == "=":
        return pattern in paths
    if modifier == "^~":
        return any(p.startswith(pattern) for p in paths)
    if modifier in ("~", "~*"):
        try:
            return any(re.search(pattern, p, re.I if modifier == "~*" else 0) for p in paths)
        except re.error as exc:
            raise DeployError("Не удалось безопасно разобрать regex location") from exc
    raise DeployError("Неподдерживаемый модификатор location nginx")


ROUTING_DIRECTIVES = frozenset(("root", "alias", "proxy_pass", "fastcgi_pass", "uwsgi_pass",
                                "scgi_pass", "grpc_pass", "rewrite", "return"))


def known_nginx_condition(words):
    """Evaluate only simple conditions for the exact apex GET requests we make.

    Unknown operands and unsupported regular expressions return None. They must
    never be assumed false when their body can change routing.
    """
    expression = " ".join(words[1:]).strip()
    if not (expression.startswith("(") and expression.endswith(")")):
        return None
    match = re.fullmatch(
        r"\s*(\$(?:host|request_method)|\$\{(?:host|request_method)\})\s+"
        r"(=|!=|~\*?|!~\*?)\s+(.+?)\s*", expression[1:-1], re.S)
    if not match:
        return None
    variable, operator, rhs = match.groups()
    name = variable[2:-1] if variable.startswith("${") else variable[1:]
    value = {"host": "azmednsk.ru", "request_method": "GET"}[name]
    if operator in ("=", "!="):
        if "$" in rhs:
            return None
        equal = value == rhs
        return equal if operator == "=" else not equal
    # A trailing regex '$' is an anchor; '$name' may be a dynamic operand.
    if len(rhs) > 256 or re.search(r"\$(?:[A-Za-z_]|\{)", rhs):
        return None
    try:
        matched = re.search(rhs, value, re.I if operator.endswith("*") else 0) is not None
    except re.error:
        return None
    return not matched if operator.startswith("!") else matched


def contains_routing(nodes):
    return any(n.words[0] in ROUTING_DIRECTIVES or
               (n.children is not None and contains_routing(n.children)) for n in nodes)


def parse_nginx_root(dump):
    nodes = nginx_expanded(dump)
    http = [n for n in nodes if n.words == ("http",) and n.children is not None]
    if len(http) > 1:
        raise DeployError("Несколько http-контекстов nginx")
    context = http[0].children if http else nodes
    inherited = [n.words[1:] for n in context if n.words[0] == "root"]
    candidates = []
    for server in context:
        if server.words != ("server",) or server.children is None:
            continue
        names = [v for n in server.children if n.words[0] == "server_name" for v in n.words[1:]]
        listens = [n.words[1:] for n in server.children if n.words[0] == "listen"]
        https = any(args and (args[0] == "443" or args[0].endswith(":443")) for args in listens)
        if "azmednsk.ru" not in names or not https:
            continue
        roots = [n.words[1:] for n in server.children if n.words[0] == "root"] or inherited
        if len(roots) != 1 or len(roots[0]) != 1:
            raise DeployError("HTTPS-vhost не имеет одного однозначного root")
        root = roots[0][0]
        if not root.startswith("/") or "$" in root or ".." in PurePosixPath(root).parts:
            raise DeployError("Динамический или относительный root nginx")
        paths = {public_path(p) for p in ALLOWED_PATHS} | {"/team/"}

        def validate(nodes_to_check):
            for node in nodes_to_check:
                key = node.words[0]
                if key == "location":
                    if node.words[1:2] and node.words[1].startswith("@"):
                        continue
                    if location_applies(node.words, paths):
                        validate(node.children or ())
                elif key == "if":
                    applies = known_nginx_condition(node.words)
                    if applies is False:
                        continue
                    if applies is None and contains_routing(node.children or ()):
                        raise DeployError("Неоднозначное if nginx с изменением маршрутизации")
                    validate(node.children or ())
                elif key == "root":
                    if node.words[1:] != (root,):
                        raise DeployError("Root /cases/ переопределён в location")
                elif key in ("alias", "proxy_pass", "fastcgi_pass", "uwsgi_pass", "scgi_pass",
                             "grpc_pass", "rewrite", "return"):
                    raise DeployError("Маршрут /cases/ содержит " + key + "; требуется адресная проверка")
                elif node.children is not None:
                    validate(node.children)
        validate(server.children)
        candidates.append(Path(root))
    if len(candidates) != 1:
        raise DeployError("Для azmednsk.ru:443 найдено HTTPS-vhost: " + str(len(candidates)))
    return candidates[0]


def discover_root():
    try:
        result = subprocess.run(["nginx", "-T"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeployError("Не удалось выполнить nginx -T") from exc
    if result.returncode or "conflicting server name" in result.stderr.lower():
        raise DeployError("nginx -T завершился ошибкой или конфликтом server_name")
    return parse_nginx_root(result.stdout)


def safe_absolute(path, may_be_missing=False):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise DeployError("Требуется абсолютный путь без '..'")
    current = Path(path.anchor)
    missing = False
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink():
            raise DeployError("Символическая ссылка в пути: " + str(current))
        if not current.exists():
            missing = True
        elif missing:
            raise DeployError("Путь изменился во время проверки")
    if missing and not may_be_missing:
        raise DeployError("Путь отсутствует: " + str(path))
    return path


def target_path(cases_root, name):
    if name not in ALLOWED_PATHS:
        raise DeployError(f"Путь вне разрешённых {len(ALLOWED_PATHS)} файлов: " + str(name))
    return safe_absolute(cases_root / name, may_be_missing=True)


def read_regular(path, missing=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        if missing:
            return None, None
        raise DeployError("Отсутствует файл: " + str(path))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DeployError("Не обычный файл: " + str(path))
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read()
        return data, {"mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid,
                      "xattrs": capture_xattrs(fd)}
    finally:
        os.close(fd)


def capture_xattrs(fd):
    try:
        return {name: base64.b64encode(os.getxattr(fd, name)).decode("ascii")
                for name in sorted(os.listxattr(fd))}
    except (OSError, AttributeError) as exc:
        raise DeployError("Не удалось прочитать extended attributes/ACL; запись запрещена") from exc


def restore_xattrs(fd, expected):
    try:
        for name in set(os.listxattr(fd)) - set(expected):
            os.removexattr(fd, name)
        for name, encoded in expected.items():
            os.setxattr(fd, name, base64.b64decode(encoded, validate=True))
        if capture_xattrs(fd) != expected:
            raise DeployError("Проверка extended attributes/ACL не пройдена")
    except (OSError, AttributeError, ValueError) as exc:
        raise DeployError("Не удалось сохранить extended attributes/ACL; замена запрещена") from exc


def current_hash(path):
    data, _ = read_regular(path, missing=True)
    return sha(data) if data is not None else None


def inspect_targets(cases_root, bundle):
    states = {}
    for name in sorted(ALLOWED_PATHS):
        path = target_path(cases_root, name)
        data, metadata = read_regular(path, missing=True)
        digest = sha(data) if data is not None else None
        if digest not in (bundle.hashes[name]["old"], bundle.hashes[name]["new"]):
            raise DeployError("Файл отличается от old/new manifest: " + name)
        states[name] = {"data": data, "metadata": metadata, "sha256": digest,
                        "pending": digest != bundle.hashes[name]["new"]}
    return states


def snapshot_neighbors(web_root):
    for name in REQUIRED_NEIGHBORS:
        path = safe_absolute(web_root / name)
        if not path.is_file():
            raise DeployError("Нет обязательного соседнего файла: " + name)
    excluded = {"team/" + p for p in ALLOWED_PATHS}
    result, total = {}, 0
    for parent, directories, files in os.walk(web_root, followlinks=False):
        parent = Path(parent)
        for name in list(directories):
            path = parent / name
            if path.is_symlink():
                result[path.relative_to(web_root).as_posix()] = {"kind": "symlink", "target": os.readlink(path)}
                directories.remove(name)
        for name in sorted(files):
            path = parent / name
            rel = path.relative_to(web_root).as_posix()
            if rel in excluded:
                continue
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                result[rel] = {"kind": "symlink", "target": os.readlink(path)}
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
                if total > MAX_NEIGHBOR_BYTES or len(result) >= MAX_NEIGHBOR_FILES:
                    raise DeployError("Защитный снимок превышает лимит; нужна адресная проверка root")
                digest = hashlib.sha256()
                with open(path, "rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                result[rel] = {"kind": "file", "sha256": digest.hexdigest(),
                               "mode": stat.S_IMODE(info.st_mode), "uid": info.st_uid, "gid": info.st_gid}
            else:
                raise DeployError("Специальный файл внутри web-root: " + rel)
    return result


def assert_neighbors(web_root, expected):
    actual = snapshot_neighbors(web_root)
    if actual != expected:
        changes = sorted(k for k in set(actual) | set(expected) if actual.get(k) != expected.get(k))
        raise DeployError("Изменились соседние файлы: " + ", ".join(changes[:8]))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_public(path):
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(ORIGIN + path, headers={
        "User-Agent": "AZMEDNSK-Gallery-Verification/1.0", "Accept-Encoding": "identity",
        "Cache-Control": "no-cache", "Pragma": "no-cache",
    })
    with opener.open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != ORIGIN + path:
            raise DeployError("HTTPS вернул неожиданный статус или перенаправление")
        body = response.read(MAX_FILE + 1)
    if len(body) > MAX_FILE:
        raise DeployError("HTTPS ответ превышает лимит")
    return body


def verify_https(expected, fetcher):
    def verify(item):
        name, digest = item
        try:
            data = fetcher(public_path(name))
            if (None if data is None else sha(data)) != digest:
                raise DeployError("HTTPS hash не совпадает")
        except Exception as exc:
            raise DeployError("HTTPS проверка не пройдена: " + public_path(name) + "; " + str(exc)) from exc
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(verify, sorted(expected.items())))


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ensure_parent(path):
    missing = []
    parent = path.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    safe_absolute(parent)
    for folder in reversed(missing):
        folder.mkdir(mode=0o755)
        fsync_dir(folder.parent)


def atomic_write(path, data, expected, metadata):
    safe_absolute(path, may_be_missing=True)
    previous, previous_metadata = read_regular(path, missing=True)
    if (sha(previous) if previous is not None else None) != expected:
        raise DeployError("Файл изменился перед записью: " + str(path))
    if previous_metadata is not None and previous_metadata != metadata:
        raise DeployError("Метаданные/ACL изменились перед записью: " + str(path))
    ensure_parent(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".az-cases-gallery-", delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            if os.geteuid() == 0:
                os.fchown(out.fileno(), metadata["uid"], metadata["gid"])
            os.fchmod(out.fileno(), metadata["mode"])
            if "xattrs" in metadata:
                restore_xattrs(out.fileno(), metadata["xattrs"])
            os.fsync(out.fileno())
            safe_absolute(path, may_be_missing=True)
            current, current_metadata = read_regular(path, missing=True)
            if ((sha(current) if current is not None else None) != expected or
                    current_metadata != previous_metadata):
                raise DeployError("Файл изменился во время подготовки записи: " + str(path))
            os.replace(temporary, path)
            fsync_dir(path.parent)
        finally:
            temporary.unlink(missing_ok=True)


def save_json(path, value):
    data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    previous, metadata = read_regular(path, missing=True)
    if metadata is None:
        metadata = {"mode": 0o600, "uid": os.geteuid(), "gid": os.getegid()}
    atomic_write(path, data, sha(previous) if previous is not None else None, metadata)


def planned_directories(cases_root, states):
    missing = set()
    for name, state in states.items():
        if not state["pending"]:
            continue
        parent = target_path(cases_root, name).parent
        while parent != cases_root and not parent.exists():
            missing.add(parent.relative_to(cases_root).as_posix())
            parent = parent.parent
    return sorted(missing, key=lambda p: (p.count("/"), p))


def make_backup(web_root, backups, bundle, states, neighbors):
    safe_absolute(backups, may_be_missing=True)
    backups.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = backups / ("team-staff-" + stamp)
    backup.mkdir(mode=0o700)
    entries = {}
    for name, state in states.items():
        item = {**bundle.hashes[name], "before": state["sha256"],
                "pending": state["pending"], "metadata": state["metadata"]}
        if state["data"] is not None:
            saved = backup / "files" / name
            saved.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(saved, "xb") as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(state["data"])
                stream.flush()
                os.fsync(stream.fileno())
            if current_hash(saved) != state["sha256"]:
                raise DeployError("Не прошла проверка резервной копии: " + name)
            item["backup_file"] = "files/" + name
        entries[name] = item
    source = Path(__file__).read_bytes()
    rollback = backup / "rollback.py"
    with open(rollback, "xb") as stream:
        os.fchmod(stream.fileno(), 0o700)
        stream.write(source)
        stream.flush()
        os.fsync(stream.fileno())
    manifest = {
        "schema": 1, "archive_sha256": ARCHIVE_SHA256,
        "web_root": str(web_root), "cases_root": str(web_root / "team"),
        "created_utc": stamp, "status": "prepared", "entries": entries,
        "new_files": sorted(n for n, s in states.items() if s["pending"] and s["data"] is None),
        "created_directories": planned_directories(web_root / "team", states),
        "neighbors_before": neighbors, "rollback_script_sha256": sha(source),
    }
    save_json(backup / "manifest.json", manifest)
    for parent, directories, _ in os.walk(backup, topdown=False):
        fsync_dir(Path(parent))
    fsync_dir(backups)
    return backup, manifest


def load_rollback_manifest(backup):
    safe_absolute(backup)
    manifest = parse_json(read_regular(backup / "manifest.json")[0])
    if manifest.get("schema") != 1 or manifest.get("archive_sha256") != ARCHIVE_SHA256:
        raise DeployError("Неизвестный manifest резервной копии")
    if set(manifest.get("entries", {})) != ALLOWED_PATHS:
        raise DeployError(f"Rollback manifest выходит за {len(ALLOWED_PATHS)} разрешённых пути")
    web_root = safe_absolute(Path(manifest["web_root"]))
    if manifest.get("cases_root") != str(web_root / "team"):
        raise DeployError("Несовпадение root в rollback manifest")
    if current_hash(backup / "rollback.py") != manifest.get("rollback_script_sha256"):
        raise DeployError("Rollback script повреждён")
    for name, item in manifest["entries"].items():
        if not isinstance(item.get("new"), str) or not HEX.fullmatch(item["new"]):
            raise DeployError("Неверный hash rollback manifest")
        if item.get("before") not in (item.get("old"), item["new"]):
            raise DeployError("Неверный исходный hash rollback manifest")
        if item.get("pending") != (item["before"] != item["new"]):
            raise DeployError("Неверный pending rollback manifest")
        if item["before"] is not None:
            if item.get("backup_file") != "files/" + name:
                raise DeployError("Неверный путь резервной копии")
            saved = safe_absolute(backup / item["backup_file"])
            if current_hash(saved) != item["before"]:
                raise DeployError("Hash резервной копии не совпадает: " + name)
    expected_new = sorted(n for n, e in manifest["entries"].items() if e["pending"] and e["before"] is None)
    if manifest.get("new_files") != expected_new:
        raise DeployError("Неверный список новых файлов rollback")
    possible_dirs = {p.as_posix() for n in ALLOWED_PATHS for p in PurePosixPath(n).parents if p.as_posix() != "."}
    if not set(manifest.get("created_directories", ())).issubset(possible_dirs):
        raise DeployError("Неверный список каталогов rollback")
    return manifest, web_root


def rollback_backup(backup, *, locked=False, log=print):
    backup = Path(backup)
    manifest, web_root = load_rollback_manifest(backup)
    root_fd = None
    if not locked:
        root_fd = os.open(web_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fcntl.flock(root_fd, fcntl.LOCK_EX)
    try:
        cases_root = safe_absolute(web_root / "team")
        neighbors = snapshot_neighbors(web_root)
        # Check every destination before restoring even the first file.
        for name, item in manifest["entries"].items():
            data, metadata = read_regular(target_path(cases_root, name), missing=True)
            actual = sha(data) if data is not None else None
            if actual not in (item["before"], item["new"]):
                raise DeployError("Rollback остановлен: current не равен saved/new: " + name)
            if not item["pending"] and actual != item["before"]:
                raise DeployError("Rollback остановлен: изменён нетронутый файл: " + name)
            if item["before"] is not None and metadata != item["metadata"]:
                raise DeployError("Rollback остановлен: метаданные/ACL изменились: " + name)
        order = sorted(manifest["entries"], key=lambda n: (n not in HTML_PATHS, n))
        for name in order:
            item = manifest["entries"][name]
            path = target_path(cases_root, name)
            if not item["pending"] or current_hash(path) == item["before"]:
                continue
            if current_hash(path) != item["new"]:
                raise DeployError("Rollback: файл изменился: " + name)
            if item["before"] is None:
                path.unlink()
                fsync_dir(path.parent)
            else:
                data = read_regular(backup / item["backup_file"])[0]
                atomic_write(path, data, item["new"], item["metadata"])
        for rel in sorted(manifest["created_directories"], key=lambda p: (-p.count("/"), p)):
            folder = safe_absolute(cases_root / rel, may_be_missing=True)
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()
                fsync_dir(folder.parent)
        for name, item in manifest["entries"].items():
            if current_hash(target_path(cases_root, name)) != item["before"]:
                raise DeployError("Rollback verification failed: " + name)
        assert_neighbors(web_root, neighbors)
        manifest["status"] = "rolled_back"
        save_json(backup / "manifest.json", manifest)
        log(f"ROLLBACK=PASS; FILES_VERIFIED={len(ALLOWED_PATHS)}; NEIGHBORS=UNCHANGED")
        return {"status": "rolled_back", "backup": str(backup)}
    finally:
        if root_fd is not None:
            os.close(root_fd)


def deploy(archive_path, web_root, backups, *, apply=False, fetcher=fetch_public, fault=None, log=print):
    """Local root/backups/fetcher injection is for tests, not exposed as CLI flags."""
    bundle = load_bundle(archive_path)
    web_root = safe_absolute(Path(web_root))
    backups = Path(backups)
    if backups == web_root or web_root in backups.parents:
        raise DeployError("Backup должен находиться вне web-root")
    cases_root = safe_absolute(web_root / "team")
    if not web_root.is_dir() or not cases_root.is_dir():
        raise DeployError("Отсутствует опубликованный каталог кейсов")
    root_fd = os.open(web_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(root_fd, fcntl.LOCK_EX)
        states = inspect_targets(cases_root, bundle)
        neighbors = snapshot_neighbors(web_root)
        verify_https({n: states[n]["sha256"] for n in HTML_PATHS}, fetcher)
        # HTTPS may take time: repeat all local guards before even creating backups.
        if any(current_hash(target_path(cases_root, n)) != s["sha256"] for n, s in states.items()):
            raise DeployError("Файлы изменились во время HTTPS preflight")
        assert_neighbors(web_root, neighbors)
        pending = sorted((n for n, s in states.items() if s["pending"]), key=lambda n: (n in HTML_PATHS, n))
        log("ROOT=" + str(web_root))
        log("ARCHIVE_SHA256=" + ARCHIVE_SHA256)
        log(f"PREFLIGHT=PASS; HTTPS_PAGES={len(HTML_PATHS)}; ALLOWED_FILES={len(ALLOWED_PATHS)}; PENDING=" + str(len(pending)))
        if not apply:
            return {"status": "check_only", "pending": len(pending), "web_root": str(web_root)}
        if not pending:
            verify_https({n: bundle.hashes[n]["new"] for n in ALLOWED_PATHS}, fetcher)
            assert_neighbors(web_root, neighbors)
            log(f"TEAM=ALREADY_INSTALLED; FILES_VERIFIED={len(ALLOWED_PATHS)}; HTTPS_FILES={len(ALLOWED_PATHS)}; NEIGHBORS=UNCHANGED")
            return {"status": "already_installed", "pending": 0, "web_root": str(web_root)}
        backup, manifest = make_backup(web_root, backups, bundle, states, neighbors)
        log("BACKUP=" + str(backup))
        log("ROLLBACK_COMMAND=python3 " + shlex.quote(str(backup / "rollback.py")))
        assert_neighbors(web_root, neighbors)
        for name, state in states.items():
            if current_hash(target_path(cases_root, name)) != state["sha256"]:
                raise DeployError("Файл изменился при резервном копировании: " + name)
        owner = cases_root.stat()
        new_metadata = {"mode": 0o644, "uid": owner.st_uid, "gid": owner.st_gid}
        manifest["status"] = "applying"
        save_json(backup / "manifest.json", manifest)
        try:
            for name in pending:
                if fault:
                    fault("before_write", name)
                atomic_write(target_path(cases_root, name), bundle.files[name], states[name]["sha256"],
                             states[name]["metadata"] or new_metadata)
                if fault:
                    fault("after_write", name)
            for name in ALLOWED_PATHS:
                if current_hash(target_path(cases_root, name)) != bundle.hashes[name]["new"]:
                    raise DeployError("Локальный postcheck не пройден: " + name)
            assert_neighbors(web_root, neighbors)
            verify_https({n: bundle.hashes[n]["new"] for n in ALLOWED_PATHS}, fetcher)
            assert_neighbors(web_root, neighbors)
            manifest["status"] = "applied"
            save_json(backup / "manifest.json", manifest)
        except BaseException as error:
            try:
                rollback_backup(backup, locked=True, log=log)
                assert_neighbors(web_root, neighbors)
            except BaseException as rollback_error:
                log("ROLLBACK=BLOCKED; BACKUP=" + str(backup))
                raise DeployError("Ошибка установки: " + str(error) + "; rollback: " + str(rollback_error)) from error
            raise DeployError(f"Установка отменена, исходные {len(ALLOWED_PATHS)} пути восстановлены: " + str(error)) from error
        log(f"TEAM=PASS; FILES_VERIFIED={len(ALLOWED_PATHS)}; HTTPS_FILES={len(ALLOWED_PATHS)}; NEIGHBORS=UNCHANGED")
        return {"status": "applied", "pending": len(pending), "backup": str(backup), "web_root": str(web_root)}
    finally:
        os.close(root_fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply and os.geteuid() != 0:
        raise DeployError("Для установки требуется root")
    deploy(None, discover_root(), Path("/var/backups/azmednsk"), apply=args.apply, fetcher=fetch_live)


PAYLOAD = """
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
AAAAAAIAAgCEAAAAPxwBAAAA
"""

if __name__ == "__main__":
    try:
        if Path(__file__).name == "rollback.py":
            rollback_backup(Path(__file__).resolve().parent)
        else:
            main()
    except (Exception, KeyboardInterrupt) as error:
        sys.exit("STOP=" + str(error))
