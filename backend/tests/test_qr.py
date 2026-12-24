import ctypes
import io
import multiprocessing
import struct
import subprocess
import sys
import time
import zlib
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path

import pytest
import zxingcpp
from PIL import Image, ImageOps

from app.qr import child, reader
from app.qr.reader import QrReport, read_qr_codes

LINK = "https://a.example.org/x"
OTHER = "http://paypa1.test/login"
FOUND = QrReport(((LINK,),), 0)
SLOW = 30.0  # Generous, so that a busy computer does not fail a test about something else.

type UseChild = Callable[[str], None]


def draw(code: zxingcpp.Barcode, scale: int) -> Image.Image:
    pixels = memoryview(code.to_image(scale=scale))
    assert pixels.shape is not None
    return Image.frombytes("L", (pixels.shape[1], pixels.shape[0]), pixels.tobytes())


def qr(text: str = LINK, scale: int = 4, *, micro: bool = False) -> Image.Image:
    kinds = zxingcpp.BarcodeFormat
    code = zxingcpp.create_barcode(text, kinds.MicroQRCode if micro else kinds.QRCode)
    return draw(code, scale)


def encode(image: Image.Image, kind: str = "PNG") -> bytes:
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def on_page(*codes: Image.Image) -> Image.Image:
    page = Image.new("RGB", (900, 500), "white")
    for position, code in enumerate(codes):
        page.paste(code.convert("RGB"), (50 + position * 400, 100))
    return page


def light_on_transparent() -> Image.Image:
    code = qr()
    image = Image.new("RGBA", code.size, (255, 255, 255, 0))
    image.putalpha(ImageOps.invert(code))
    return image


def dark_on_transparent() -> Image.Image:
    code = qr()
    image = Image.new("RGBA", code.size, (0, 0, 0, 0))
    image.putalpha(ImageOps.invert(code))
    return image


def sixteen_bit() -> Image.Image:
    """A dark theme: every pixel is far above 255 but in the lower part of the 16-bit range."""
    return qr().convert("I").point(lambda v: v * 60 + 1000).convert("I;16")


def animation(blank_frames: int, code_at: int) -> bytes:
    code = qr()
    # Slightly different frames, because Pillow merges identical ones.
    frames = [Image.new("L", code.size, 255 - i) for i in range(blank_frames)]
    frames.insert(code_at, code)
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:])
    return out.getvalue()


def huge_png(side: int) -> bytes:
    """A small file that claims to be side x side pixels."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)
    body = zlib.compress(bytes(1_000_000))
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", body) + chunk(b"IEND", b"")
    )


@pytest.fixture
def use_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> UseChild:
    """Run the real child program with some lines changed, or another program."""

    def use(code: str) -> None:
        program = tmp_path / "program.py"
        program.write_text(code, encoding="utf-8")
        monkeypatch.setattr(reader, "_CHILD", program)

    return use


def patched(code: str) -> str:
    return f"""
import os, sys, time
sys.path.insert(0, {str(Path(child.__file__).parent)!r})
import child
real = child.read_image
{code}
child.main()
"""


# --- Reading ---


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(encode(qr()), id="plain"),
        pytest.param(encode(qr(), "JPEG"), id="jpeg"),
        pytest.param(encode(qr(), "WEBP"), id="webp"),
        pytest.param(encode(qr(), "BMP"), id="bmp"),
        pytest.param(encode(qr(), "GIF"), id="gif"),
        pytest.param(encode(ImageOps.invert(qr())), id="inverted"),
        pytest.param(encode(qr().rotate(90)), id="rotated-90"),
        pytest.param(encode(qr().rotate(30, expand=True, fillcolor=255)), id="rotated-30"),
        pytest.param(encode(dark_on_transparent()), id="transparent"),
        pytest.param(encode(light_on_transparent()), id="transparent-light"),
        pytest.param(encode(sixteen_bit()), id="16-bit"),
        pytest.param(encode(qr(scale=1)), id="tiny"),
        pytest.param(encode(on_page(qr())), id="in-a-page"),
        pytest.param(animation(1, 1), id="second-frame"),
    ],
)
def test_reads_a_code(data: bytes) -> None:
    assert read_qr_codes([data], SLOW) == FOUND


def test_reads_micro_qr() -> None:
    assert read_qr_codes([encode(qr("12345", micro=True))], SLOW).texts == (("12345",),)


def test_reads_every_code_and_keeps_the_image_order() -> None:
    both = encode(on_page(qr(), qr(OTHER)))
    blank = encode(Image.new("RGB", (300, 200), "white"))
    report = read_qr_codes([blank, both, encode(qr(OTHER))], SLOW)
    assert report.not_read == 0
    assert report.texts[0] == ()
    assert sorted(report.texts[1]) == sorted([LINK, OTHER])
    assert report.texts[2] == (OTHER,)


def test_other_barcodes_are_ignored() -> None:
    code = zxingcpp.create_barcode(LINK, zxingcpp.BarcodeFormat.DataMatrix)
    assert read_qr_codes([encode(draw(code, 4))], SLOW) == QrReport(((),), 0)


def test_no_images_starts_no_process(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", fail)
    assert read_qr_codes([]) == QrReport((), 0)
    assert read_qr_codes([b"", bytes(child.MAX_IMAGE_BYTES + 1)]) == QrReport(((), ()), 2)


# --- Images that cannot be checked ---


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(encode(on_page(qr()))[:-200], id="cut-off"),
        pytest.param(b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, id="damaged"),
        pytest.param(b"<svg xmlns='http://www.w3.org/2000/svg'/>", id="svg"),
        pytest.param(encode(qr(), "TIFF"), id="tiff"),
        pytest.param(encode(qr(), "PPM"), id="ppm"),
        pytest.param(huge_png(6_000), id="above-the-pixel-limit"),
        pytest.param(huge_png(60_000), id="decompression-bomb"),
    ],
)
def test_unreadable_image_does_not_affect_the_next(data: bytes) -> None:
    assert read_qr_codes([data, encode(qr())], SLOW) == QrReport(((), (LINK,)), 1)


def test_long_animation_is_counted_as_not_fully_checked() -> None:
    late = child.MAX_FRAMES
    assert read_qr_codes([animation(late, 1)], SLOW) == QrReport(((LINK,),), 1)
    assert read_qr_codes([animation(late, late)], SLOW) == QrReport(((),), 1)


def test_too_many_images_are_counted() -> None:
    links = [f"{LINK}{i}" for i in range(reader.MAX_IMAGES + 2)]
    report = read_qr_codes([encode(qr(link)) for link in links], SLOW)
    assert report.texts == (*((link,) for link in links[:-2]), (), ())
    assert report.not_read == 2
    assert report.left_out == 2


def test_a_repeated_image_is_read_once() -> None:
    logo = encode(qr("logo"))
    report = read_qr_codes([logo] * (reader.MAX_IMAGES + 5) + [encode(qr())], SLOW)
    assert (report.texts[0], report.texts[-1]) == (("logo",), (LINK,))
    assert report.not_read == report.left_out == 0


def test_too_many_codes_are_counted() -> None:
    page = Image.new("L", (700, 400), 255)
    for i in range(child.MAX_CODES + 2):
        page.paste(qr(f"https://a.example.org/{i}", 3), (i % 6 * 110, i // 6 * 150))
    report = read_qr_codes([encode(page)], SLOW)
    assert len(report.texts[0]) == child.MAX_CODES
    assert report.not_read == 1


# --- Failures of the child ---


def test_time_limit_keeps_earlier_results(use_child: UseChild) -> None:
    use_child(
        patched(
            "child.read_image = lambda d: time.sleep(60) if d == b'slow' else ([d.decode()], True)"
        )
    )
    started = time.monotonic()
    report = read_qr_codes([b"first", b"slow", b"third"], 4.0)
    assert time.monotonic() - started < 10
    assert report == QrReport((("first",), (), ()), 2)


def test_crash_keeps_earlier_results(use_child: UseChild) -> None:
    use_child(patched("child.read_image = lambda d: os._exit(3) if d == b'crash' else real(d)"))
    report = read_qr_codes([encode(qr()), b"crash", encode(qr("after"))], SLOW)
    assert report == QrReport(((LINK,), (), ()), 2)


def test_child_that_cannot_start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(reader, "_CHILD", tmp_path / "missing.py")
    assert read_qr_codes([encode(qr())], SLOW) == QrReport(((),), 1)
    monkeypatch.setattr(reader, "_command", lambda: [str(tmp_path / "missing")])
    assert read_qr_codes([encode(qr())], SLOW) == QrReport(((),), 1)


def test_memory_limit(use_child: UseChild) -> None:
    use_child(
        patched(f"""
def allocate(data):
    size = {child.MAX_MEMORY_BYTES} if data == b'big' else 1_000_000
    try:
        bytearray(size)
    except MemoryError:
        return ["refused"], False
    return ["allowed"], True
child.read_image = allocate
""")
    )
    assert read_qr_codes([b"big", b"small"], SLOW) == QrReport((("refused",), ("allowed",)), 1)


@pytest.mark.parametrize(
    "line",
    [
        b"",
        b"\n",
        b"not json\n",
        b"\xff\xfe\n",
        b"[0, true, ['x']]\n",
        b'{"0": ["x"]}\n',
        b'[1, true, ["x"]]\n',
        b'[false, true, ["x"]]\n',
        b'[0, 1, ["x"]]\n',
        b"[0, true, [5]]\n",
        b'[0, true, "x"]\n',
        b'[0, true, ["\\ud800"]]\n',
        b'[0, true, ["no line end"]]',
        b"[0, true, [" + b'"x",' * child.MAX_CODES + b'"x"]]\n',
        b'[0, true, ["' + b"x" * (child.MAX_TEXT_CHARS + 1) + b'"]]\n',
        b"[" * 100_000 + b"\n",
        b"x" * 3_000_000,
    ],
    ids=lambda line: repr(line[:30]),
)
def test_hostile_output_is_refused(line: bytes, use_child: UseChild, tmp_path: Path) -> None:
    (tmp_path / "output").write_bytes(line)
    use_child(
        "import pathlib, sys\n"
        "sys.stdout.buffer.write(pathlib.Path(__file__).with_name('output').read_bytes())"
    )
    assert read_qr_codes([b"image"], SLOW) == QrReport(((),), 1)


def test_endless_output_ends(use_child: UseChild) -> None:
    use_child("import sys\nwhile True: sys.stdout.buffer.write(b'x' * 65536)")
    assert read_qr_codes([b"image"], SLOW) == QrReport(((),), 1)


# --- Confinement ---


def test_environment_holds_no_secrets(use_child: UseChild, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PHISHGUARD_TEST_SECRET", "not-for-the-child")
    use_child(patched("child.read_image = lambda d: ([' '.join(os.environ).upper()], True)"))
    names = read_qr_codes([b"image"], SLOW).texts[0][0].split()
    assert set(names) <= {"SYSTEMROOT", "LC_CTYPE"}


ATTEMPTS = """
import socket, subprocess
target = os.path.join({folder!r}, "written")
def write():
    with open(target, "w") as file:
        file.write("x")
attempts = {{
    "socket": socket.socket,
    "process": lambda: subprocess.Popen([sys.executable, "-c", ""]),
    "shell": lambda: os.system("exit 0") and 1 / 0,
    "write": write,
    "os.open": lambda: os.open(target, os.O_CREAT | os.O_WRONLY),
    "remove": lambda: os.remove(__file__),
}}
def attempt(data):
    try:
        attempts[data.decode()]()
    except Exception as error:
        return [type(error).__name__], True
    return ["allowed"], True
child.read_image = attempt
"""


def test_guard_blocks_network_processes_and_writes(use_child: UseChild, tmp_path: Path) -> None:
    use_child(patched(ATTEMPTS.format(folder=str(tmp_path))))
    names = [b"socket", b"process", b"shell", b"write", b"os.open", b"remove"]
    report = read_qr_codes(names, SLOW)
    assert report == QrReport((("PermissionError",),) * len(names), 0)
    assert not (tmp_path / "written").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="checks the Windows limits")
def test_windows_itself_blocks_processes_and_writes(use_child: UseChild, tmp_path: Path) -> None:
    no_guard = "child._guard = lambda event, args: None\n"
    use_child(patched(no_guard + ATTEMPTS.format(folder=str(tmp_path))))
    report = read_qr_codes([b"process", b"write", b"remove"], SLOW)
    assert len(report.texts) == 3
    assert ("allowed",) not in report.texts
    assert not (tmp_path / "written").exists()


def test_child_never_loads_imagemath(use_child: UseChild) -> None:
    # CVE-2026-137940 has no fixed Pillow release and is limited to ImageMath.
    use_child(
        patched("""
def loaded(data):
    real(data)
    return [str("PIL.Image" in sys.modules), str("PIL.ImageMath" in sys.modules)], True
child.read_image = loaded
""")
    )
    assert read_qr_codes([encode(qr())], SLOW).texts == (("True", "False"),)


def _read_and_send(pipe: Connection, data: bytes) -> None:
    pipe.send(read_qr_codes([data], SLOW))


def test_works_inside_a_daemonic_process() -> None:
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_read_and_send, args=(sender, encode(qr())), daemon=True)
    process.start()
    try:
        assert receiver.poll(SLOW)
        assert receiver.recv() == FOUND
    finally:
        process.kill()
        process.join()


def _hang(pipe: Connection, program: Path) -> None:
    class Announced(subprocess.Popen[bytes]):
        def __init__(self, *args: object, **options: object) -> None:
            super().__init__(*args, **options)  # type: ignore[call-overload]
            pipe.send(self.pid)

    reader._CHILD = program
    subprocess.Popen = Announced  # type: ignore[assignment,misc]
    read_qr_codes([b"image"], 60)


def _is_running(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel32.OpenProcess(0x00100000, False, pid))  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return bool(kernel32.WaitForSingleObject(handle, 0) == 0x102)  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]
    except OSError:
        return False
    return state != "Z"


def test_child_dies_with_its_parent(use_child: UseChild, tmp_path: Path) -> None:
    ready = tmp_path / "ready"
    # Written before the child gives up its rights.
    use_child(
        patched(f"open({str(ready)!r}, 'w').close()\nchild.read_image = lambda d: time.sleep(60)")
    )
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_hang, args=(sender, reader._CHILD), daemon=True)
    process.start()
    try:
        assert receiver.poll(SLOW)
        pid = receiver.recv()
        deadline = time.monotonic() + SLOW
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(1)  # Lets the child take its image and start the endless work.
        assert _is_running(pid)
    finally:
        process.kill()
        process.join()
    deadline = time.monotonic() + 10
    while _is_running(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _is_running(pid)
