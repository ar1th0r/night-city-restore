"""Resolve and assemble historical Steam depot content for snapshots."""

import hashlib
import stat
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from night_city_restore.core.files import absolute, capacity, digest, disjoint, exists, inspect, path_key, relative
from night_city_restore.steam.plans import EXE, depot_files

GENERATED_CACHE = {"r6/cache/final.redscripts.modded", "r6/cache/final.redscripts.ts"}


class DepotSources:
    def __init__(self, args, game, plans=(), login=None):
        library = game.parent.parent
        self.content = [args.content] if args.content else [args.steam / "steamapps/content", library / "content"]
        self.manifests = [args.steam / "depotcache", library / "depotcache"]
        if args.manifests:
            self.manifests.insert(0, args.manifests)
        self.downloads = args.store / "downloads"
        self.downloader = args.downloader
        self.login = login
        self.branches = {depot: plan.branch for plan in plans for depot in plan.depots if plan.branch}

    def cache(self, depot):
        return depot.content_dir(self.downloads) / depot.manifest

    def download(self, depot, *options):
        dest = absolute(self.cache(depot))
        dest.mkdir(parents=True, exist_ok=True)
        if "-validate" in options:
            # Validate at target offsets in place, even if a prior run marked the depot installed.
            absolute(dest / ".DepotDownloader/depot.config").unlink(missing_ok=True)
        print(f"Depot {depot.depot}, Manifest {depot.manifest}", flush=True)
        branch = self.branches.get(depot, "public")
        self.login.download([str(self.downloader), "-app", depot.app, "-depot", depot.depot,
                             "-manifest", depot.manifest, "-branch", branch, "-dir", str(dest), *options])

    def manifest(self, depot):
        generated = self.cache(depot) / ".DepotDownloader" / depot.filename
        candidates = [folder / depot.filename for folder in self.manifests] + [generated]
        for path in candidates:
            if path.is_file():
                return absolute(path)
        if self.downloader and self.login:
            self.download(depot, "-manifest-only")
            if generated.is_file():
                return absolute(generated)
        hint = "Use --manifests or --downloader." if self.login else "Use --manifests to provide the binary manifest."
        raise ValueError(f"Missing depot manifest {depot.filename}. {hint}")

    def catalog(self, depots):
        files = {}
        for depot in depots:
            records = list(depot_files(self.manifest(depot), depot, with_chunks=True))
            if not records:
                raise ValueError(f"Empty depot manifest: {depot.filename}")
            for item in records:
                # Steam uses the later depot when depots share a path.
                files[path_key(item.path)] = item
        return files

    def matching_download(self, item):
        depot = item.depot
        for folder in [self.cache(depot), *(depot.content_dir(root) for root in self.content)]:
            path = folder / item.path
            if folder == self.cache(depot):
                depot_cache_file(path)
            if self.matches(path, item):
                return path
        return None

    @staticmethod
    def matches(path, item):
        if not exists(path):
            return False
        info = inspect(absolute(path))
        return stat.S_ISREG(info.st_mode) and info.st_size == item.size and digest(path, "sha1") == item.sha1


def depot_cache_file(path):
    if not exists(path):
        return None
    info = inspect(absolute(path))
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"Expected a private depot cache file: {path}")
    return info


def depot_cache_bytes(path, size):
    info = depot_cache_file(path)
    if info is None or getattr(info, "st_file_attributes", 0) & (
            stat.FILE_ATTRIBUTE_SPARSE_FILE | stat.FILE_ATTRIBUTE_COMPRESSED):
        return 0
    return min(info.st_size, size)


def read_depot_chunk(stream, chunk, offset):
    stream.seek(offset)
    data = stream.read(chunk.size)
    if len(data) == chunk.size and hashlib.sha1(data).digest() == chunk.sha1:
        return data
    return None


def seed_depot_file(dest, target, live_path, live_file):
    info = depot_cache_file(dest)
    if target.size == 0:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("r+b" if info else "xb") as output:
            output.truncate(0)
        return 0, 0
    if not target.chunks:
        return 0, target.size
    if info is None and live_path is None:
        return 0, sum(chunk.compressed_size for chunk in target.chunks)

    offsets = ({(chunk.sha1, chunk.size): chunk.offset for chunk in live_file.chunks}
               if live_file and live_file.chunks else None)
    reused = download = 0
    with ExitStack() as stack:
        source = stack.enter_context(live_path.open("rb")) if live_path else None
        output = stack.enter_context(dest.open("r+b")) if info else None
        for chunk in target.chunks:
            if info and chunk.offset + chunk.size <= info.st_size and read_depot_chunk(output, chunk, chunk.offset):
                reused += chunk.size
                continue
            offset = chunk.offset if offsets is None else offsets.get((chunk.sha1, chunk.size))
            data = read_depot_chunk(source, chunk, offset) if source is not None and offset is not None else None
            if data is None:
                download += chunk.compressed_size
                continue
            if output is None:
                dest.parent.mkdir(parents=True, exist_ok=True)
                output = stack.enter_context(dest.open("xb"))
            output.seek(chunk.offset)
            output.write(data)
            reused += chunk.size
        if output is not None:
            output.truncate(target.size)
    return reused, download


def historical_files(args, game, game_files, links, loose, current, wanted, base_size, login):
    sources = DepotSources(args, game, (current, wanted), login)
    if args.content:
        disjoint(game, args.staging, args.store, args.content)
    print("Reading Steam manifests and checking for matching local files.", flush=True)
    live_catalog = sources.catalog(current.depots)
    wanted_catalog = sources.catalog(wanted.depots)
    if path_key(EXE) not in wanted_catalog:
        raise ValueError("The target depots do not contain Cyberpunk2077.exe.")
    overlay = {
        key for key in game_files
        if (key in links or key in loose or (key not in live_catalog and key not in wanted_catalog))
        and key not in GENERATED_CACHE and not key.startswith("r6/cache/modded/")
    }
    for value in args.keep_file:
        key = path_key(relative(value))
        if key not in game_files:
            raise ValueError(f"--keep-file path is missing from the game directory: {value}")
        overlay.add(key)
    overlay.update(links)
    if path_key(EXE) in overlay:
        raise ValueError("A historical snapshot requires the executable from the target Steam depot.")
    selected = {key: (game_files[key][0], game / game_files[key][0], game_files[key][1], None)
                for key in overlay}
    cached = set()
    missing = defaultdict(list)
    for key, item in wanted_catalog.items():
        if key in overlay:
            continue
        candidate = None
        if key in game_files and item.size == game_files[key][1]:
            live = game / game_files[key][0]
            if sources.matches(live, item):
                candidate = live
        if candidate is None:
            candidate = sources.matching_download(item)
        if candidate is None:
            missing[item.depot].append(item)
        else:
            selected[key] = (item.path, candidate, item.size, item.sha1)
            if candidate.is_relative_to(sources.cache(item.depot)):
                cached.add(candidate)
    if not args.downloader and any(item.size for items in missing.values() for item in items):
        for depot, items in missing.items():
            size = sum(item.size for item in items)
            print(f"{depot.console}    ({len(items)} missing files, {size / 1024**3:.2f} GiB required)")
        raise ValueError("Steam files are missing or do not match. Import the console downloads "
                         "or pass --downloader.")
    outstanding = sum(item.size - depot_cache_bytes(sources.cache(depot) / item.path, item.size)
                      for depot, items in missing.items() for item in items)
    capacity([(args.store, base_size + outstanding + sum(item[2] for item in selected.values()
                                                        if item[1] not in cached))])
    downloads = defaultdict(list)
    reused_bytes = download_bytes = 0
    if missing:
        print("Checking Steam chunks in the installed game and download cache.", flush=True)
    for depot, items in missing.items():
        for item in items:
            key = path_key(item.path)
            current_path = game / game_files[key][0] if key in game_files else None
            dest = absolute(sources.cache(depot) / item.path)
            reused, estimate = seed_depot_file(dest, item, current_path, live_catalog.get(key))
            reused_bytes += reused
            download_bytes += estimate
            if estimate:
                downloads[depot].append(item)
            else:
                if not sources.matches(dest, item):
                    raise ValueError(f"Locally assembled file does not match the Steam manifest: {item.path}")
                selected[key] = (item.path, dest, item.size, item.sha1)
                cached.add(dest)
    if missing:
        print(f"Reused {reused_bytes / 1024**3:.2f} GiB of verified local chunks. "
              f"Estimated Steam download: {download_bytes:,} bytes.", flush=True)
    for index, (depot, items) in enumerate(downloads.items(), 1):
        print(f"Downloading files for depot {index} of {len(downloads)}.", flush=True)
        dest = absolute(sources.cache(depot))
        dest.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="ncr-filelist-") as directory:
            filelist = Path(directory) / "files.txt"
            filelist.write_text("".join(item.path.as_posix() + "\n" for item in items), encoding="utf-8")
            sources.download(depot, "-validate", "-filelist", str(filelist))
        for item in items:
            downloaded = dest / item.path
            if not sources.matches(downloaded, item):
                raise ValueError(f"Downloaded file does not match Steam depot {depot.depot}, "
                                 f"manifest {depot.manifest}: {item.path}")
            selected[path_key(item.path)] = (item.path, downloaded, item.size, item.sha1)
            cached.add(downloaded)
    return selected, cached
