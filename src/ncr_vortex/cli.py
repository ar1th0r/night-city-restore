"""Offline profile tools with explicit opt-in native Vortex deployment."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from night_city_restore.core.files import absolute, read_json
from night_city_restore.version import __version__


def main(argv=None):
    cli = argparse.ArgumentParser(prog="ncr-vortex", description=__doc__)
    cli.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    for flag, help_text in {
        "data": "Vortex user-data directory containing state.v2 (default: APPDATA/Vortex)",
        "runtime": "Trusted runtime directory with classic-level 3.0.0 (default: private setup runtime)",
        "node": "Override node.exe; otherwise use the private runtime or PATH",
        "exe": "Vortex executable; launched only for explicit deployment",
        "backups": "Private full-database backup directory (default: LOCALAPPDATA/NightCityRestore/vortex-backups)",
    }.items():
        cli.add_argument("--vortex-" + flag, type=Path, help=help_text)
    actions = cli.add_subparsers(dest="action", required=True)
    actions.add_parser("list-profiles", help="List saved Cyberpunk profiles and active selection")
    for name in ("list-mods", "list-enabled", "list-disabled"):
        actions.add_parser(name, help={"list-mods": "List manager records and profile-only references",
                                     "list-enabled": "List explicit enabled entries",
                                     "list-disabled": "List effective disabled entries, retaining raw absence"}[name]).add_argument("profile")
    for name in ("enable", "disable"):
        action = actions.add_parser(name, help=f"{name.title()} one or more installed mods in one backed-up batch")
        action.add_argument("profile"); action.add_argument("mods", nargs="+")
        action.add_argument("--deploy", action="store_true", help="Open/use Vortex and deploy the entire selected profile after saving")
        action.add_argument("--deploy-timeout", type=int, default=180, metavar="SECONDS", help="Deployment deadline, 10-600 seconds")
    batch = actions.add_parser("set-mods", help="Apply mixed flags from a JSON array in one backed-up batch")
    batch.add_argument("profile"); batch.add_argument("changes", type=Path)
    batch.add_argument("--deploy", action="store_true", help="Deploy the entire selected profile after saving")
    batch.add_argument("--deploy-timeout", type=int, default=180, metavar="SECONDS")
    actions.add_parser("backup", help="Create a private full database backup")
    actions.add_parser("restore", help="Restore the entire logical database, with a pre-restore backup").add_argument("backup")
    native = actions.add_parser("deploy", help="Explicitly open/use Vortex and deploy the entire active profile")
    native.add_argument("profile")
    native.add_argument("--deploy-timeout", type=int, default=180, metavar="SECONDS")
    actions.add_parser("install-extension", help="Install the packaged deploy extension while Vortex is closed")
    inspection = actions.add_parser("deploy-status", help="Inspect the most recent deployment coordination/result")
    inspection.add_argument("--clear", action="store_true", help="Clear expired coordination only after Vortex is closed; does not undo deployment")
    args = cli.parse_args(argv)
    if hasattr(args, "deploy_timeout") and not 10 <= args.deploy_timeout <= 600:
        cli.error("--deploy-timeout must be between 10 and 600 seconds")
    try:
        from .deploy import deploy, install_extension, status, check_extension, paths, validate_expected
        if args.action == "deploy":
            result = deploy(args.profile, data=args.vortex_data, executable=args.vortex_exe,
                            backups=args.vortex_backups, timeout=args.deploy_timeout, start=True)
            print(json.dumps(result, ensure_ascii=False, indent=2)); return 0
        if args.action == "install-extension":
            print(json.dumps(install_extension(args.vortex_data, args.vortex_exe), ensure_ascii=False, indent=2)); return 0
        if args.action == "deploy-status":
            print(json.dumps(status(clear=args.clear), ensure_ascii=False, indent=2)); return 0
        if getattr(args, "deploy", False):
            # Missing extension must fail before changing database flags.
            data, _ = paths(args.vortex_data, args.vortex_exe)
            check_extension(data)
        from .database import Offline
        provider = Offline(data=args.vortex_data, runtime=args.vortex_runtime, node=args.vortex_node,
                           executable=args.vortex_exe, backups=args.vortex_backups)
        if args.action == "backup":
            result = {"backup": provider.backup()}
        elif args.action == "restore":
            result = {**provider.mutate(restore=args.backup), "scope": "entire-vortex-database"}
        elif args.action in ("enable", "disable", "set-mods"):
            changes = read_json(absolute(args.changes)) if args.action == "set-mods" else [
                {"id": name, "enabled": args.action == "enable"} for name in args.mods]
            if args.deploy:
                validate_expected(changes)
            result = provider.mutate(args.profile, changes)
            if args.deploy:
                try:
                    result["deployment"] = deploy(args.profile, data=args.vortex_data, executable=args.vortex_exe,
                        backups=args.vortex_backups, timeout=args.deploy_timeout, start=True, expected=changes)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    result["deployment"] = {"state": "failed-or-unknown", "message": str(error)}
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                    print("ncr-vortex: profile changes were saved; deployment did not complete successfully. "
                          "No automatic database rollback. Inspect deploy-status.", file=sys.stderr)
                    return 1
        else:
            view = provider.read()
            if args.action == "list-profiles":
                result = [{key: p[key] for key in ("id", "name", "active")} for p in view["profiles"]]
            else:
                matches = [p for p in view["profiles"] if p["id"] == args.profile]
                if len(matches) != 1:
                    raise ValueError("Unknown Cyberpunk profile ID.")
                rows = matches[0]["mods"]
                result = [{**row, "effectiveEnabled": row["enabled"] is True,
                           "installed": row.get("installationState") == "installed"}
                          for row in rows if args.action == "list-mods"
                          or args.action == "list-enabled" and row["enabled"] is True
                          or args.action == "list-disabled" and row["enabled"] is not True]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        if args.action == "deploy" or getattr(args, "deploy", False):
            print("ncr-vortex: waiting cancelled. Profile flags may already be saved and native deployment may continue. "
                  "Inspect deploy-status and preserve backups; Vortex was not terminated.", file=sys.stderr)
        else:
            print("ncr-vortex: cancelled; preserve any pending write record and backup.", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"ncr-vortex: {error}", file=sys.stderr); return 1
