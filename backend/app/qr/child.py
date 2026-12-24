"""Sandboxed program that finds QR codes in untrusted images. Started by reader.py, by path.

Input: for each image, a 4-byte length and the bytes. Output: one JSON line per image,
[index, fully checked, [texts]].

What confines it, set up before the image libraries load:
- Windows: the parent's job object (memory limit, no child processes, dies with the parent), and
  low integrity, which stops writes to normal user files.
- Linux: resource limits (memory, CPU time, no processes, no file growth), death with the parent
  and, only where the system allows it, an empty network namespace.
- Everywhere: an audit hook that blocks sockets, new processes and file changes made from Python.

What this does not guarantee: an audit hook does not stop native code. A memory-corruption bug in an
image library could still read the user's files, and use the network on Windows or where the Linux
namespace is refused. Only OS-level isolation, such as a container network policy, closes that gap.

This file must import nothing from the application: it runs without it on the path.
"""

import io
import json
import os
import struct
import sys
from collections.abc import Iterator
from typing import TYPE_CHECKING, BinaryIO

if TYPE_CHECKING:
    from PIL import Image

MAX_IMAGE_BYTES = 10_000_000
MAX_PIXELS = 25_000_000
MAX_FRAMES = 5
MAX_CODES = 10
MAX_TEXT_CHARS = 7_089  # The most one QR code can hold, so a real code is never cut.
MAX_MEMORY_BYTES = 512 * 1024 * 1024
MAX_CPU_SECONDS = 30
MAX_OPEN_FILES = 64
FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "BMP")
ENLARGE_BELOW_PIXELS = 400_000
ENLARGE_FACTOR = 3

_BLOCKED_EVENTS = (
    "socket.",
    "subprocess.",
    "ctypes.",
    "winreg.",
    "_winapi.",
    "pty.",
    "shutil.",
    "os.exec",
    "os.fork",
    "os.posix_spawn",
    "os.spawn",
    "os.startfile",
    "os.system",
    "os.chmod",
    "os.chown",
    "os.link",
    "os.mkdir",
    "os.remove",
    "os.rename",
    "os.rmdir",
    "os.symlink",
    "os.truncate",
)
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC


def _guard(event: str, args: tuple[object, ...]) -> None:
    if event.startswith(_BLOCKED_EVENTS):
        raise PermissionError(event)
    if event == "open" and (not isinstance(args[2], int) or args[2] & _WRITE_FLAGS):
        raise PermissionError(event)


def restrict_process() -> None:
    """Give up rights at the OS level. A failed resource limit ends the program."""
    import ctypes

    if sys.platform == "win32":
        from ctypes import wintypes

        class Label(ctypes.Structure):
            _fields_ = (("sid", ctypes.c_void_p), ("attributes", wintypes.DWORD))

        kernel32 = ctypes.WinDLL("kernel32")
        advapi32 = ctypes.WinDLL("advapi32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p)
        advapi32.ConvertStringSidToSidW.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p)
        advapi32.SetTokenInformation.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        token = wintypes.HANDLE()
        label = Label(None, 0x20)  # SE_GROUP_INTEGRITY
        token_rights = 0x80 | 0x08  # TOKEN_ADJUST_DEFAULT | TOKEN_QUERY
        if not (
            advapi32.OpenProcessToken(
                kernel32.GetCurrentProcess(), token_rights, ctypes.byref(token)
            )
            and advapi32.ConvertStringSidToSidW("S-1-16-4096", ctypes.byref(label))  # Low
            and advapi32.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label))
        ):
            raise OSError("could not lower the integrity level")
    else:
        import resource

        if sys.platform == "linux":
            libc = ctypes.CDLL(None)
            # Not permitted on every system, so a refusal is accepted.
            libc.unshare(0x10000000 | 0x40000000)  # CLONE_NEWUSER | CLONE_NEWNET
            # After unshare, which resets it. If the parent is already gone, stdin is at its end.
            libc.prctl(1, 9, 0, 0, 0)  # PR_SET_PDEATHSIG, SIGKILL
            libc.prctl(38, 1, 0, 0, 0)  # PR_SET_NO_NEW_PRIVS
        for limit, value in (
            (resource.RLIMIT_AS, MAX_MEMORY_BYTES),
            (resource.RLIMIT_CPU, MAX_CPU_SECONDS),
            (resource.RLIMIT_NOFILE, MAX_OPEN_FILES),
            (resource.RLIMIT_NPROC, 0),
            (resource.RLIMIT_FSIZE, 0),
            (resource.RLIMIT_CORE, 0),
        ):
            hard = resource.getrlimit(limit)[1]
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(limit, (value, value))


def load_decoders() -> None:
    """Import everything a decoder needs, so nothing is loaded later from inside the guard."""
    import zxingcpp  # noqa: F401
    from PIL import (  # noqa: F401
        BmpImagePlugin,
        GifImagePlugin,
        Image,
        JpegImagePlugin,
        MpoImagePlugin,
        PngImagePlugin,
        WebPImagePlugin,
    )

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def _grayscale(image: Image.Image) -> Iterator[Image.Image]:
    from PIL import Image

    if image.mode.startswith("I;16"):
        # A plain conversion would turn every value above 255 white.
        yield image.point(lambda value: value * (1 / 256)).convert("L")
        return
    if not image.has_transparency_data:
        yield image.convert("L")
        return
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    gray = rgba.convert("L")
    # A light code on a transparent background only shows on a dark email.
    for background in (255, 0):
        flat = Image.new("L", gray.size, background)
        flat.paste(gray, mask=alpha)
        yield flat


def _find_codes(gray: Image.Image) -> Iterator[str]:
    import zxingcpp
    from PIL import Image

    views = [gray]
    if gray.width * gray.height <= ENLARGE_BELOW_PIXELS:
        size = (gray.width * ENLARGE_FACTOR, gray.height * ENLARGE_FACTOR)
        views.append(gray.resize(size, Image.Resampling.BICUBIC))
    kinds = zxingcpp.BarcodeFormat
    for view in views:
        for code in zxingcpp.read_barcodes(
            view,
            formats=kinds.QRCode | kinds.MicroQRCode | kinds.RMQRCode,
            text_mode=zxingcpp.TextMode.Plain,
        ):
            yield code.text


def read_image(data: bytes) -> tuple[list[str], bool]:
    """The distinct texts found, and whether the whole image was checked."""
    from PIL import Image

    texts: list[str] = []
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            for frame in range(MAX_FRAMES + 1):
                if frame:
                    # The extra pictures in a phone photo are previews, not an animation.
                    if image.format == "MPO":
                        break
                    try:
                        image.seek(frame)
                    except EOFError:
                        break
                if frame == MAX_FRAMES or image.width * image.height > MAX_PIXELS:
                    return texts, False
                for gray in _grayscale(image):
                    for text in _find_codes(gray):
                        if text in texts:
                            continue
                        if len(texts) == MAX_CODES or len(text) > MAX_TEXT_CHARS:
                            return texts, False
                        texts.append(text)
    except Exception:  # Any failure, including no memory, means "not checked".
        return texts, False
    return texts, True


def serve(source: BinaryIO, target: BinaryIO, first: bytes) -> None:
    header = first
    index = 0
    while len(header) == 4:
        (size,) = struct.unpack("<I", header)
        data = source.read(size)
        if len(data) != size:
            return
        texts, complete = read_image(data)
        target.write(json.dumps([index, complete, texts]).encode() + b"\n")
        target.flush()
        index += 1
        header = source.read(4)


def main() -> None:
    restrict_process()
    # The parent sends the first bytes only once its own limits are in place.
    first = sys.stdin.buffer.read(4)
    if len(first) != 4:
        return
    sys.path.extend(sys.argv[1:])
    load_decoders()
    sys.addaudithook(_guard)
    serve(sys.stdin.buffer, sys.stdout.buffer, first)


if __name__ == "__main__":
    main()
