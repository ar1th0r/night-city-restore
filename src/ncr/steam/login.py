"""Keep DepotDownloader's Steam QR sign-in visible and cancellable."""

import codecs
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep


QR_HEADER = "Use the Steam Mobile App to sign in with this QR code:"
QR_REFRESH = "The QR code has changed:"
LOGIN_APPROVED = re.compile(
    r"Success! Next time you can login with -username ([A-Za-z0-9_]+) -remember-password instead of -qr\."
)
TRANSIENT_LOGIN_ERROR = re.compile(
    r"Failed to authenticate with Steam: .*\b(?:AsyncJobFailedException|TimeoutException)\b.*"
    r"|Could not connect to Steam after \d+ tries"
    r"|Unable to login to Steam3: ServiceUnavailable"
)


@dataclass(frozen=True)
class DownloadResult:
    code: int
    retry: bool
    account: str | None = None
    session_rejected: bool = False


@contextmanager
def qr_terminal():
    if not sys.stdout.isatty() or os.name != "nt":
        yield sys.stdout.isatty()
        return

    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdout.fileno()))
    mode = wintypes.DWORD()
    enable_processed_output = 0x0001
    enable_virtual_terminal_processing = 0x0004
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(
            handle, mode.value | enable_processed_output | enable_virtual_terminal_processing):
        yield False
        return
    try:
        yield True
    finally:
        kernel.SetConsoleMode(handle, mode.value)


def compact_qr(rows):
    # DepotDownloader uses two columns per module. Pack two module rows into one
    # character row so the whole code fits in a standard PowerShell window.
    if len(rows) % 2:
        rows = [*rows, " " * len(rows[0])]
    return "\n".join(
        "".join(" ▄▀█"[2 * (top == "█") + (bottom == "█")]
                for top, bottom in zip(upper[::2], lower[::2]))
        for upper, lower in zip(rows[::2], rows[1::2])
    )


def console_byte_encoding():
    if os.name != "nt":
        return "utf-8"

    import ctypes

    code_page = ctypes.WinDLL("kernel32").GetConsoleOutputCP()
    if code_page not in (0, 65001):
        try:
            return codecs.lookup(f"cp{code_page}").name
        except LookupError:
            pass
    return "oem"


def read_output(pipe, lines):
    try:
        encoding = console_byte_encoding()
        for raw in pipe:
            # A redirected .NET console may still write QR blocks in the Windows code page.
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                line = raw.decode(encoding, errors="replace")
            if line.endswith("\r\n"):
                line = line[:-2] + "\n"
            lines.put(line)
    finally:
        lines.put(None)


def download_attempt(command, cwd, redraw):
    options = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=options) as process:
        lines = Queue()
        # A Windows pipe read can block even after Ctrl+C. Keep that read off the main thread.
        reader = Thread(target=read_output, args=(process.stdout, lines), daemon=True)
        reader.start()
        alternate = transient_error = initialization_failed = False
        account = None
        session_rejected = False
        rows = None
        try:
            while True:
                try:
                    line = lines.get(timeout=0.2)
                except Empty:
                    continue
                if line is None:
                    break
                message = line.rstrip("\r\n")
                if redraw and message == QR_HEADER:
                    rows = []
                    continue
                if rows is not None:
                    if message and not set(message).difference(" █") and (
                            not rows or len(message) == len(rows[0])):
                        rows.append(message)
                        if len(rows) * 2 == len(rows[0]):
                            if not alternate:
                                alternate = True
                                print("\x1b[?1049h", end="", flush=True)
                            print("\x1b[H\x1b[2JScan with the Steam Mobile App and approve the sign-in.\n"
                                  "Waiting for Steam. Press Ctrl+C to cancel.\n\n"
                                  f"\x1b[30;107m{compact_qr(rows)}\x1b[0m", end="", flush=True)
                            rows = None
                        continue
                    print(QR_HEADER, *rows, sep="\n", flush=True)
                    rows = None
                if redraw and message == QR_REFRESH:
                    continue
                if alternate and (not message or message.strip() == "Done!" or message.startswith((
                        "Retrying Steam3 connection", "Lost connection to Steam", "Connection to Steam failed"))):
                    continue
                if alternate:
                    print("\x1b[?1049l", end="", flush=True)
                    alternate = False
                transient_error |= bool(TRANSIENT_LOGIN_ERROR.fullmatch(message))
                initialization_failed |= message == "Error: InitializeSteam failed"
                if approved := LOGIN_APPROVED.fullmatch(message):
                    account = approved[1]
                    print("Steam sign-in approved.", flush=True)
                    continue
                if message.startswith(("Access token was rejected (", "Enter account password for ")):
                    session_rejected = True
                    continue
                if message.startswith("Logging '") and message.endswith("' into Steam3..."):
                    continue
                print(line, end="", flush=True)
            return DownloadResult(process.wait(), transient_error and initialization_failed, account, session_rejected)
        finally:
            if process.poll() is None:
                process.kill()
            reader.join()
            if alternate:
                print("\x1b[0m\x1b[?1049l", end="", flush=True)


class DepotLogin:
    def __init__(self, resources):
        self.resources = resources
        self.cwd = None
        self.account = None

    def download(self, command):
        if self.cwd is None:
            self.cwd = Path(self.resources.enter_context(TemporaryDirectory(prefix="ncr-steam-")))

        with qr_terminal() as redraw:
            if self.account:
                print("Reusing the Steam sign-in for this snapshot.", flush=True)
            else:
                print("Steam sign-in waits for approval. Press Ctrl+C to cancel.", flush=True)
            while True:
                auth = ["-username", self.account] if self.account else ["-qr"]
                result = download_attempt([*command, *auth, "-remember-password"], self.cwd, redraw)
                if self.account and result.session_rejected:
                    self.account = None
                    print("Steam could not reuse the sign-in. Scan the new QR code to continue.", flush=True)
                    continue
                if not result.code:
                    self.account = result.account or self.account
                    return
                if not result.retry:
                    raise ValueError(f"DepotDownloader exited with code {result.code}. "
                                     "Check its output above and your Steam account's access to the depot.")
                print("Steam sign-in was interrupted. Retrying in 5 seconds. Press Ctrl+C to cancel.", flush=True)
                sleep(5)
