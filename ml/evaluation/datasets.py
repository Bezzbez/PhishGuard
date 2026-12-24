"""Download, verify and read the email collections. See ../DATASETS.md for origin and terms.

Archives are never unpacked to disk. Two huge collections are sampled while downloading, always the
same way, and only the sample is kept.
"""

import csv
import gzip
import hashlib
import io
import json
import re
import tarfile
import time
import tomllib
import urllib.request
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE.parent / "data"
MANIFEST = HERE / "datasets.toml"

# Busy user lists and the announcement list, one month in each of two years.
_LISTS = ("announce", "users@httpd", "users@tomcat", "users@kafka", "user@spark", "users@maven",
          "users@airflow", "user@flink", "users@cloudstack", "users@activemq")  # fmt: skip
_MONTHS = ("2024-06", "2025-06")


@dataclass(frozen=True)
class Dataset:
    name: str
    label: str
    split: str
    format: str
    url: str
    sha256: str
    sample: int = 0
    skip: int = 0  # leaves out the emails of an earlier sample

    @property
    def path(self) -> Path:
        # Both halves of PhishPLENS come from one file.
        shared = {"plens": "phishplens.zip", "sicurre": "sicurre.csv"}
        return DATA / shared.get(self.format, self.name)

    def messages(self) -> Iterator[bytes]:
        if self.format == "tar":
            with tarfile.open(self.path) as archive:
                for member in archive:
                    # Each archive also holds a "cmds" file, which is not an email.
                    if member.isfile() and not member.name.endswith("cmds"):
                        handle = archive.extractfile(member)
                        if handle:
                            yield _strip_envelope(handle.read())
        elif self.format in {"enron", "github"}:
            with zipfile.ZipFile(self.path) as archive:
                for name in archive.namelist():
                    yield _strip_envelope(archive.read(name))
        elif self.format == "sicurre":
            table = self.path.read_text(encoding="utf-8")
            wanted = "phishing" if self.label == "phishing" else "legitimate"
            for row in csv.DictReader(io.StringIO(table)):
                if row["label"] == wanted:
                    yield _as_email(row["text"])
        elif self.format == "plens":
            yield from self._plens()
        else:
            chunks = re.split(rb"(?m)^(?=From \S+.*\d{4}\r?$)", self.path.read_bytes())
            for chunk in chunks:
                if chunk.strip() and b"FOLDER INTERNAL DATA" not in chunk[:2000]:
                    yield _strip_envelope(chunk)

    def _plens(self) -> Iterator[bytes]:
        wanted = {"phishing": "phishing", "legitimate": "ham"}[self.label]
        with zipfile.ZipFile(self.path) as archive:
            # "crafted" is left out: the authors wrote those emails for the dataset.
            for part in ("university", "private"):
                table = archive.read(f"{part}/labels_{part}.csv").decode("utf-8-sig")
                names = {
                    r["file"] for r in csv.DictReader(io.StringIO(table))
                    if r["classification"].strip() == wanted
                }  # fmt: skip
                for path in sorted(archive.namelist()):
                    if path.startswith(f"{part}/") and path.rpartition("/")[2] in names:
                        yield archive.read(path)


def _as_email(text: str) -> bytes:
    """Sicurre has only texts, often on one line, where the subject cannot be told from the body."""
    mail = EmailMessage()
    # The author replaced every link with [URL]. A link to nowhere stands in for it again.
    text = text.replace("[URL]", "https://link.example.net/")
    mail.set_content(text.removeprefix("Objet :").strip())
    return mail.as_bytes()


def _strip_envelope(raw: bytes) -> bytes:
    return raw.partition(b"\n")[2] if raw.startswith(b"From ") else raw


def load(*splits: str) -> list[Dataset]:
    entries = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))["dataset"]
    return [d for d in (Dataset(**e) for e in entries) if not splits or d.split in splits]


def download(url: str, seconds: float = 600) -> bytes:
    """The limit covers the whole download, so a server that only trickles cannot stall it."""
    end = time.monotonic() + seconds
    parts = []
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - pinned https URLs
        while part := response.read1(1 << 16):
            parts.append(part)
            if time.monotonic() > end:
                raise TimeoutError(f"slow download: {url}")
    return b"".join(parts)


def _write_sample(path: Path, messages: dict[str, bytes]) -> None:
    """A zip without dates or compression differences, so its hash only depends on the content."""
    partial = path.with_suffix(".partial")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(messages):
            archive.writestr(zipfile.ZipInfo(name), messages[name])
    partial.replace(path)


def _rank(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def _get_enron(dataset: Dataset) -> None:
    """Reads 440 MB once and keeps a sample of received mail."""
    kept: dict[str, bytes] = {}
    with (
        urllib.request.urlopen(dataset.url, timeout=60) as response,  # noqa: S310
        tarfile.open(fileobj=response, mode="r|gz") as archive,
    ):
        for member in archive:
            # About one in seven, which leaves more than the sample size.
            chosen = "/inbox/" in member.name and _rank(member.name) < "24"
            if member.isfile() and chosen and (handle := archive.extractfile(member)):
                kept[member.name] = handle.read()
    names = sorted(kept, key=_rank)[: dataset.sample]
    _write_sample(dataset.path, {n: kept[n] for n in names})


def github_tree(url: str) -> dict[str, str]:
    """The emails of one commit, with their Git hashes."""
    repo, commit = re.fullmatch(r"https://github\.com/(.+)/tree/(\w+)", url).groups()  # type: ignore[union-attr]
    tree = json.loads(
        download(f"https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1")
    )
    if tree["truncated"]:
        raise SystemExit("GitHub did not list every file")
    return {i["path"]: i["sha"] for i in tree["tree"] if i["path"].endswith(".eml")}


def github_blobs(url: str, blobs: dict[str, str]) -> dict[str, bytes]:
    """Files of one commit, each checked against its Git hash."""
    base = url.replace("github.com", "raw.githubusercontent.com").replace("/tree/", "/")

    def get(name: str) -> bytes:
        for attempt in range(3):
            try:
                data = download(f"{base}/{name}", 120)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2)
        digest = hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False)
        if digest.hexdigest() != blobs[name]:
            raise SystemExit(f"{name}: the file does not match its Git hash")
        return data

    with ThreadPoolExecutor(12) as pool:
        return dict(zip(blobs, pool.map(get, blobs), strict=True))


def github_files(dataset: Dataset, count: int) -> dict[str, bytes]:
    """The first files of the sample, from one commit."""
    blobs = github_tree(dataset.url)
    names = sorted(blobs, key=_rank)[dataset.skip :][:count]
    return github_blobs(dataset.url, {n: blobs[n] for n in names})


def _get_github(dataset: Dataset) -> None:
    _write_sample(dataset.path, github_files(dataset, dataset.sample))


def _get_apache(dataset: Dataset) -> None:
    """Keeps finished parts, so that an interrupted download can go on."""
    folder = DATA / "apache-parts"
    folder.mkdir(exist_ok=True)

    def get(item: tuple[str, str]) -> bytes:
        name, _, project = item[0].partition("@")
        path = folder / f"{name}-{project}-{item[1]}"
        if not path.exists():
            domain = f"{project}.apache.org".lstrip(".")
            url = f"{dataset.url}?list={name}&domain={domain}&d={item[1]}"
            for attempt in range(3):
                try:
                    data = download(url, seconds=90)
                    break
                except OSError:
                    if attempt == 2:
                        raise
            path.write_bytes(data.rstrip() + b"\n\n")
            print(f"  {path.name}: {len(data) // 1000} KB", flush=True)
        return path.read_bytes()

    # Few connections, because this is a volunteer-run archive.
    with ThreadPoolExecutor(4) as pool:
        parts = pool.map(get, [(name, month) for name in _LISTS for month in _MONTHS])
        dataset.path.write_bytes(b"".join(parts))
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()


def _get_mailman(dataset: Dataset) -> None:
    """One week per quarter of each list, from the archive's own export function."""
    parts = []
    for name in ("python-list@python.org", "tutor@python.org", "matplotlib-users@python.org"):
        for month in ("2024-03", "2024-09", "2025-03", "2025-09"):
            url = f"{dataset.url}/{name}/export/x.mbox.gz?start={month}-01&end={month}-22"
            parts.append(gzip.decompress(download(url, seconds=90)).rstrip() + b"\n\n")
    dataset.path.write_bytes(b"".join(parts))


def fetch(dataset: Dataset) -> None:
    """Download if needed. A changed file is an error, because results would not compare."""
    DATA.mkdir(exist_ok=True)
    if not dataset.path.exists():
        print(f"downloading {dataset.name}")
        special = {
            "enron": _get_enron, "github": _get_github, "apache": _get_apache,
            "mailman": _get_mailman,
        }  # fmt: skip
        if dataset.format in special:
            special[dataset.format](dataset)
        else:
            dataset.path.write_bytes(download(dataset.url))
    digest = hashlib.sha256(dataset.path.read_bytes()).hexdigest()
    if not dataset.sha256:
        text = MANIFEST.read_text(encoding="utf-8")
        start = text.index(f'name = "{dataset.name}"\n')
        new = text[:start] + text[start:].replace('sha256 = ""', f'sha256 = "{digest}"', 1)
        MANIFEST.write_text(new, encoding="utf-8", newline="\n")
    elif digest != dataset.sha256:
        raise SystemExit(f"{dataset.name}: the file does not match the recorded SHA-256")


if __name__ == "__main__":
    for item in load():
        fetch(item)
    print("all datasets present")
