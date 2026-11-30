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
HASHES = {'index.html': {'old': '149badcd3974ab04ebfd2a24036b57000a753d9e17bc339bd99ba36ad77bcf5c', 'new': 'e9466e1466b22d9349b43473a68261bcb37fae48cff9f96d8a08062dd94f47a9'}, 'photos/kontonistova-sofia.webp': {'old': None, 'new': '809bbb57b5cab701fd1a314ee612b7f2640c3e9d886fd69e91e4a49124d0fda8'}}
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
hAAAAKkcAQAAAA==
"""

if __name__ == "__main__":
    try:
        if Path(__file__).name == "rollback.py":
            rollback_backup(Path(__file__).resolve().parent)
        else:
            main()
    except (Exception, KeyboardInterrupt) as error:
        sys.exit("STOP=" + str(error))
