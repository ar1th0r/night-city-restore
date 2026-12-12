"""Read Windows game versions, Steam app metadata, and depot manifests."""

import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from night_city_restore.core.files import absolute, relative

APP = "1091500"
MAIN = "1091501"
EXE = Path("bin/x64/Cyberpunk2077.exe")


def game_paths(steam: Path):
    vdf = absolute(steam / "steamapps/libraryfolders.vdf")
    libraries = [steam]
    if vdf.is_file():
        for path in re.findall(r'^\s*"path"\s+"((?:\\.|[^"\\])+)"', vdf.read_text(encoding="utf-8-sig"), re.M):
            library = Path(path.replace("\\\\", "\\"))
            if not library.is_absolute():
                raise ValueError(f"Expected an absolute Steam library path in {vdf}: {library}")
            libraries.append(library)
    seen = set()
    for library in dict.fromkeys(libraries):
        apps = library / "steamapps"
        acf = absolute(apps / f"appmanifest_{APP}.acf")
        if not acf.is_file():
            continue
        app = acf_get(parse_acf(acf.read_text(encoding="utf-8-sig")), "AppState")
        if acf_get(app, "appid") != APP:
            raise ValueError(f"Wrong app ID in {acf}. Specify --game to select an installation explicitly.")
        name = install_directory(app)
        game = absolute(apps / "common" / name)
        if game not in seen and absolute(game / EXE).is_file():
            seen.add(game)
            yield game


def install_directory(app) -> Path:
    name = relative(acf_get(app, "installdir", ""))
    if len(name.parts) != 1:
        raise ValueError("Expected one installation directory name in the Steam app manifest.")
    return name


def steam_root():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                return Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            pass
    return Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"


@dataclass(frozen=True)
class Depot:
    app: str
    depot: str
    manifest: str

    def __post_init__(self):
        if not all(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,19}", value)
                   for value in (self.app, self.depot, self.manifest)):
            raise ValueError("Steam IDs must be positive decimal strings.")

    @property
    def filename(self):
        return f"{self.depot}_{self.manifest}.manifest"

    @property
    def console(self):
        return f"download_depot {self.app} {self.depot} {self.manifest}"

    def content_dir(self, content):
        return content / f"app_{self.app}" / f"depot_{self.depot}"


def installed(data: str):
    app = acf_get(parse_acf(data), "AppState")
    section = acf_get(app, "InstalledDepots")
    if acf_get(app, "appid") != APP or not isinstance(section, dict):
        raise ValueError("No installed Cyberpunk depots found in the Steam app manifest.")
    depots = []
    for depot, fields in section.items():
        if not isinstance(fields, dict):
            raise ValueError(f"Invalid record for Steam depot {depot}.")
        # REDmod is served by the base app, unlike the Phantom Liberty depots.
        dlc = acf_get(fields, "dlcappid")
        depots.append(Depot(APP if dlc in (None, "2060310") else dlc, depot, acf_get(fields, "manifest", "")))
    if MAIN not in {d.depot for d in depots}:
        raise ValueError("The Steam app manifest does not identify a Windows base depot.")
    config = acf_get(app, "UserConfig", {})
    if not isinstance(config, dict):
        raise ValueError("Invalid UserConfig in the Steam app manifest.")
    return acf_get(app, "buildid"), acf_get(config, "language"), depots


def installed_branch(data: str) -> str:
    app = acf_get(parse_acf(data), "AppState")
    config = acf_get(app, "UserConfig", {})
    return acf_get(config, "BetaKey", "public")


def parse_acf(text):
    """Parse Steam's quoted KeyValues app state while retaining its field names."""
    scanner = re.compile(r'\s+|//[^\r\n]*|"(?:\\.|[^"\\])*"|[{}]')
    tokens = []
    offset = 0
    for item in scanner.finditer(text):
        if item.start() != offset:
            raise ValueError("Unsupported syntax in the Steam app manifest.")
        offset = item.end()
        token = item[0]
        if token[0] in '"{}':
            tokens.append(token)
    if offset != len(text):
        raise ValueError("Unexpected data at the end of the Steam app manifest.")

    def unquote(token):
        if not token.startswith('"'):
            raise ValueError("Expected a quoted Steam app manifest value.")
        return re.sub(r'\\(["\\])', r'\1', token[1:-1])

    def read_section(index, depth=0):
        entries = {}
        keys = set()
        while index < len(tokens) and tokens[index] != "}":
            name = unquote(tokens[index])
            if name.casefold() in keys:
                raise ValueError(f"Duplicate Steam app manifest field: {name}")
            keys.add(name.casefold())
            index += 1
            if index >= len(tokens):
                raise ValueError("Truncated Steam app manifest.")
            if tokens[index] == "{":
                if depth >= 16:
                    raise ValueError("Steam app manifest nesting exceeds the supported depth.")
                entries[name], index = read_section(index + 1, depth + 1)
            else:
                entries[name] = unquote(tokens[index])
                index += 1
        if depth:
            if index >= len(tokens):
                raise ValueError("Unclosed section in the Steam app manifest.")
            index += 1
        return entries, index

    data, end = read_section(0)
    if end != len(tokens) or len(data) != 1 or not isinstance(acf_get(data, "AppState"), dict):
        raise ValueError("Expected one AppState section in the Steam app manifest.")
    return data


def acf_get(section, field, default=None):
    return next((value for name, value in section.items() if name.casefold() == field.casefold()), default)


def acf_set(section, field, value):
    name = next((name for name in section if name.casefold() == field.casefold()), field)
    if value is None:
        section.pop(name, None)
    else:
        section[name] = value


def format_acf(section, indent=""):
    def quote(value):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

    lines = []
    for name, value in section.items():
        if isinstance(value, dict):
            lines.extend((indent + quote(name), indent + "{", format_acf(value, indent + "\t"), indent + "}"))
        else:
            lines.append(indent + quote(name) + "\t\t" + quote(value))
    return "\n".join(lines)


def steam_install_record(data, game, plan, depot_sizes):
    """Prepare a branch-matched install record for an idle Steam client."""
    text = data.decode("utf-8-sig")
    document = parse_acf(text)
    app = acf_get(document, "AppState")
    if acf_get(app, "appid") != APP or install_directory(app).name.casefold() != game.name.casefold():
        raise ValueError("The Steam app manifest does not describe this Cyberpunk installation.")
    build = acf_get(app, "buildid")
    if (acf_get(app, "StateFlags") != "4" or acf_get(app, "StagingSize", "0") != "0"
            or acf_get(app, "TargetBuildID", build) != build):
        raise ValueError("Steam has an unfinished operation for Cyberpunk. Complete it before using --sync-steam.")
    old_depots = acf_get(app, "InstalledDepots")
    if not isinstance(old_depots, dict):
        raise ValueError("Missing InstalledDepots section in the Steam app manifest.")
    depots = {}
    for item in plan.depots:
        fields = {"manifest": item.manifest, "size": str(depot_sizes[item.depot])}
        dlc = item.app if item.app != APP else acf_get(old_depots.get(item.depot, {}), "dlcappid")
        if item.depot == "2060310":
            dlc = "2060310"
        if dlc:
            fields["dlcappid"] = dlc
        depots[item.depot] = fields
    acf_set(app, "InstalledDepots", depots)
    acf_set(app, "SizeOnDisk", str(sum(depot_sizes.values())))
    acf_set(app, "buildid", plan.build)
    acf_set(app, "TargetBuildID", plan.build)
    for name in ("UserConfig", "MountedConfig"):
        config = acf_get(app, name, {})
        if not isinstance(config, dict):
            raise ValueError(f"Expected a {name} section in the Steam app manifest.")
        acf_set(config, "BetaKey", plan.branch if plan.branch != "public" else None)
        acf_set(app, name, config)
    result = format_acf(document) + "\n"
    if b"\r\n" in data:
        result = result.replace("\n", "\r\n")
    return result.encode("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8")


def protobuf_varint(data, offset):
    value = 0
    for shift in range(0, 70, 7):
        byte = data[offset]
        offset += 1
        if shift == 63 and byte > 1:
            break
        value |= (byte & 0x7f) << shift
        if byte < 0x80:
            return value, offset
    raise ValueError("Invalid Steam manifest field.")


def protobuf_fields(data):
    offset = 0
    while offset < len(data):
        tag, offset = protobuf_varint(data, offset)
        wire = tag & 7
        if wire == 5:
            value = struct.unpack_from("<I", data, offset)[0]
            offset += 4
        elif wire in (0, 2):
            value, offset = protobuf_varint(data, offset)
        else:
            raise ValueError(f"Unsupported Steam manifest field type: {wire}")
        if wire == 2:
            end = offset + value
            if end > len(data):
                raise ValueError("Truncated Steam manifest field.")
            value, offset = data[offset:end], end
        yield tag >> 3, value


@dataclass(frozen=True)
class SteamChunk:
    sha1: bytes
    offset: int
    size: int
    compressed_size: int


@dataclass(frozen=True)
class SteamFile:
    path: Path
    size: int
    sha1: str
    depot: Depot
    chunks: tuple[SteamChunk, ...] = ()


def file_chunks(mappings, size):
    chunks = []
    for mapping in mappings:
        fields = dict(protobuf_fields(mapping))
        if not isinstance(fields.get(1), memoryview):
            raise ValueError("Invalid Steam chunk hash.")
        chunks.append(SteamChunk(bytes(fields[1]), fields.get(3, 0), fields[4], fields.get(5) or fields[4]))
    chunks.sort(key=lambda chunk: chunk.offset)
    end = 0
    for chunk in chunks:
        if len(chunk.sha1) != 20 or chunk.offset != end or not 0 < chunk.size <= size - end:
            raise ValueError("Invalid Steam chunk layout.")
        end += chunk.size
    if chunks and end != size:
        raise ValueError("Steam chunks do not cover the complete file.")
    return tuple(chunks)


def depot_files(manifest, depot, *, with_chunks=False):
    # https://github.com/SteamDatabase/Protobufs/blob/master/steam/content_manifest.proto
    data = memoryview(manifest.read_bytes())
    try:
        magic, size = struct.unpack_from("<II", data)
        payload_end = size + 8
        meta_magic, meta_size = struct.unpack_from("<II", data, payload_end)
        if (magic, meta_magic) != (0x71F617D0, 0x1F4812BE) or payload_end + 8 + meta_size > len(data):
            raise ValueError("Unknown Steam manifest format.")
        metadata = dict(protobuf_fields(data[payload_end + 8:payload_end + 8 + meta_size]))
        if metadata.get(4) or (metadata.get(1), metadata.get(2)) != (int(depot.depot), int(depot.manifest)):
            raise ValueError("Steam manifest ID mismatch or encrypted file names.")
        for number, mapping in protobuf_fields(data[8:payload_end]):
            if number != 1:
                continue
            fields = {}
            chunks = []
            for tag, value in protobuf_fields(mapping):
                if tag == 6:
                    if with_chunks:
                        chunks.append(value)
                else:
                    fields[tag] = value
            if fields.get(3, 0) & 64:  # Directory
                continue
            if fields.get(7) or len(fields.get(5, b"")) != 20:
                raise ValueError("Steam manifest contains a link or lacks a SHA-1 file hash.")
            if not isinstance(fields.get(1), memoryview) or type(fields.get(2, 0)) is not int:
                raise ValueError("Invalid filename or size in Steam manifest.")
            path = relative(bytes(fields[1]).decode("utf-8").rstrip("\0"))
            size = fields.get(2, 0)
            content_hash = fields[5].hex()
            if size == 0 and content_hash == "0" * 40:
                # Steam uses an all-zero file hash for some empty marker files.
                content_hash = "da39a3ee5e6b4b0d3255bfef95601890afd80709"
            yield SteamFile(path, size, content_hash, depot, file_chunks(chunks, size))
    except (ValueError, KeyError, IndexError, TypeError, struct.error) as error:
        raise ValueError(f"{manifest}: {error}") from error


def product_version(exe):
    """Read the game patch version without launching the executable."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("version")
    size = api.GetFileVersionInfoSizeW
    size.argtypes = [wintypes.LPCWSTR, wintypes.LPDWORD]
    size.restype = wintypes.DWORD
    read = api.GetFileVersionInfoW
    read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
    read.restype = wintypes.BOOL
    query = api.VerQueryValueW
    query.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), wintypes.PUINT]
    query.restype = wintypes.BOOL

    length = size(str(exe), None)
    if not length:
        return None
    buffer = ctypes.create_string_buffer(length)
    if not read(str(exe), 0, length, buffer):
        return None
    value, count = ctypes.c_void_p(), wintypes.UINT()
    if (not query(buffer, r"\VarFileInfo\Translation", ctypes.byref(value), ctypes.byref(count))
            or count.value % 4):
        return None
    translations = ctypes.string_at(value, count.value)
    for language, codepage in struct.iter_unpack("<HH", translations):
        key = rf"\StringFileInfo\{language:04x}{codepage:04x}\ProductVersion"
        if query(buffer, key, ctypes.byref(value), ctypes.byref(count)):
            patch = ctypes.wstring_at(value, count.value).strip("\0 ")
            if re.fullmatch(r"\d+(?:\.\d+)+", patch):
                return patch
    return None


def cstring(data, offset):
    end = data.index(b"\0", offset)
    return data[offset:end].decode("utf-8", errors="replace"), end + 1


def string_table(data, pos, count):
    if count > len(data) - pos:
        raise ValueError("Invalid appinfo string count.")
    strings = []
    for _ in range(count):
        value, pos = cstring(data, pos)
        strings.append(value)
    return strings


def binary_keyvalues(data, keys):
    """Decode the binary KeyValues types used by Steam app records."""
    pos, stack = 0, [{}]
    while pos < len(data):
        kind = data[pos]
        pos += 1
        if kind == 8:
            if len(stack) > 1:
                stack.pop()
                continue
            if pos == len(data):
                return stack[0]
            raise ValueError("Unexpected data after Steam KeyValues object.")
        if keys is None:
            key, pos = cstring(data, pos)
        else:
            key = keys[struct.unpack_from("<I", data, pos)[0]]
            pos += 4
        if kind == 0:
            branch = stack[-1].setdefault(key, {})
            if not isinstance(branch, dict):
                raise ValueError("Conflicting Steam KeyValues types.")
            stack.append(branch)
        elif kind == 1:
            stack[-1][key], pos = cstring(data, pos)
        else:
            fmt = {2: "<i", 3: "<f", 4: "<I", 6: "<I", 7: "<Q", 10: "<q"}.get(kind)
            if fmt is None:
                raise ValueError(f"Unsupported Steam KeyValues type: {kind}")
            stack[-1][key] = struct.unpack_from(fmt, data, pos)[0]
            pos += struct.calcsize(fmt)
    raise ValueError("Truncated Steam KeyValues object.")


def app_records(data, wanted):
    # Cache layouts documented by https://github.com/xPaw/SteamAppInfo.
    magic, _ = struct.unpack_from("<II", data)
    version = magic & 0xFF
    if magic >> 8 != 0x075644 or version not in (39, 40, 41, 42):
        raise ValueError("Unsupported Steam appinfo cache format.")
    if version == 42:
        _, _, count, index_size, strings, table_size, data_size, _, _ = struct.unpack_from("<9I", data, 8)
        pos = 44
        index_end = pos + index_size
        data_start = index_end + table_size
        if data_start + data_size > len(data) or count * 16 > index_size:
            raise ValueError("Invalid Steam appinfo shard size.")
        keys = string_table(data[:data_start], index_end, strings)
        for _ in range(count):
            app, offset, size, summary = struct.unpack_from("<IIII", data, pos)
            pos += 16 + summary
            if pos > index_end or size <= 20 or offset + size > data_size:
                raise ValueError("Invalid Steam appinfo shard entry.")
            if str(app) in wanted:
                yield str(app), binary_keyvalues(data[data_start + offset + 20:data_start + offset + size], keys)
        return
    pos, limit, keys = 8, len(data), None
    if version == 41:
        limit = struct.unpack_from("<Q", data, pos)[0]
        if not 16 <= limit <= len(data) - 4:
            raise ValueError("Invalid Steam appinfo string table offset.")
        count = struct.unpack_from("<I", data, limit)[0]
        keys = string_table(data, limit + 4, count)
        pos = 16
    while pos + 4 <= limit:
        app = struct.unpack_from("<I", data, pos)[0]
        if app == 0:
            return
        size = struct.unpack_from("<I", data, pos + 4)[0]
        start, end = pos + (48 if version == 39 else 68), pos + 8 + size
        if not start < end <= limit:
            raise ValueError("Invalid Steam appinfo record size.")
        if str(app) in wanted:
            yield str(app), binary_keyvalues(data[start:end], keys)
        pos = end
    raise ValueError("Truncated Steam appinfo index.")


def app_metadata(steam, app_ids):
    result = {}
    wanted = set(app_ids)
    cache = absolute(steam / "appcache")
    files = sorted(absolute(cache / "appinfo").glob("appinfo_*.vdf")) or [cache / "appinfo.vdf"]
    for path in files:
        path = absolute(path)
        if not path.is_file():
            continue
        try:
            for app, record in app_records(path.read_bytes(), wanted - result.keys()):
                root = record.get("appinfo", record)
                if root.get("depots"):
                    result[app] = root
            if wanted <= result.keys():
                break
        except (ValueError, IndexError, KeyError, struct.error) as error:
            raise ValueError(f"Cannot read Steam app metadata from {path}: {error}") from error
    return result


@dataclass(frozen=True)
class VersionPlan:
    version: str | None
    build: str | None
    depots: list[Depot]
    branch: str | None = None

    def __post_init__(self):
        for label in (self.version, self.branch):
            if label is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}", label):
                raise ValueError(f"Invalid version or branch name: {label!r}")
        if self.build is not None and not re.fullmatch(r"[1-9][0-9]{0,19}", self.build):
            raise ValueError("A Steam build ID must be a positive decimal string.")
        if (len({item.depot for item in self.depots}) != len(self.depots)
                or not any(item.app == APP and item.depot == MAIN for item in self.depots)):
            raise ValueError("A depot plan must contain the Windows base depot and no duplicate depot IDs.")

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get("depots"), list):
            raise ValueError("Expected a JSON object with a depots list.")
        return cls(data.get("version"), data.get("build"),
                   [Depot(**row) for row in data["depots"]], data.get("branch"))


@dataclass(frozen=True)
class SteamBranch:
    name: str
    build: str
    description: str
    built: int

    @property
    def patch(self):
        match = re.search(r"(?<!\d)\d+(?:\.\d+)+(?!\d)", self.description)
        return match[0] if match else None

    def plan(self, apps, installed_depots):
        depots = []
        for depot in installed_depots:
            owner = apps.get(depot.app, {})
            catalog = owner.get("depots", {})
            manifest = catalog.get(depot.depot, {}).get("manifests", {}).get(self.name, {}).get("gid")
            if manifest:
                depots.append(Depot(depot.app, depot.depot, str(manifest)))
                continue
            release = int(owner.get("common", {}).get("steam_release_date", 0))
            if depot.app != APP and 0 < self.built < release:
                continue
            raise ValueError(f"Steam branch {self.name!r} has no manifest for installed depot "
                             f"{depot.app}/{depot.depot}. Supply an exact plan with --depots.")
        return VersionPlan(self.patch, self.build, depots, self.name)


def public_branches(apps):
    depot_info = apps.get(APP, {}).get("depots", {})
    branches = [
        SteamBranch(name, str(entry["buildid"]), entry.get("description", ""), int(entry.get("timebuildupdated", 0)))
        for name, entry in depot_info.get("branches", {}).items()
        if entry.get("buildid") and entry.get("pwdrequired") in (None, 0, "0")
    ]
    if not branches:
        raise ValueError("No Cyberpunk branches in Steam's local cache. Refresh Steam app info or use --depots.")
    return branches


def resolve_branch(selector, branches):
    exact = [branch for branch in branches if selector.casefold() == branch.name.casefold()]
    matches = exact or [branch for branch in branches if selector in (branch.build, branch.patch)]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Version {selector!r} is ambiguous. Use a branch name from --branches.")
    raise ValueError(f"Version {selector!r} is unavailable in Steam's local branch cache. "
                     "Use --branches or supply exact historical manifests with --depots.")
