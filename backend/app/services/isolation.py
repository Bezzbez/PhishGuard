"""Runs one analysis in its own process, so a hostile email cannot hang or crash the API.

Keep the imports light: every new process repeats them.
"""

import multiprocessing
from multiprocessing.connection import Connection

from app.engine.analyze import analyze
from app.engine.models import AnalysisResult, InputType, Known, Limits
from app.engine.parsing.parser import EmbeddedNotFoundError, NotAnEmailError
from app.qr.reader import read_qr_codes

# Per key, and at most five keys are fetched. The rest of the time is for the analysis.
_DNS_SECONDS = 2.0


class AnalysisTimeoutError(Exception):
    pass


class AnalysisCrashedError(Exception):
    pass


def _work(
    pipe: Connection,
    data: bytes,
    input_type: InputType,
    limits: Limits,
    trusted: frozenset[str],
    embedded_index: int | None,
    dns_servers: tuple[str, ...],
    known: Known | None,
) -> None:
    try:
        dkim_keys = None
        if dns_servers:
            # Loaded only when an administrator turned the lookup on.
            from app.services.dkim_dns import dns_lookup

            dkim_keys = dns_lookup(dns_servers, _DNS_SECONDS)
        result = analyze(
            data,
            input_type,
            limits=limits,
            trusted_authserv_ids=trusted,
            embedded_index=embedded_index,
            read_images=read_qr_codes,
            dkim_keys=dkim_keys,
            known=known,
        )
        pipe.send(("ok", result))
    except (NotAnEmailError, EmbeddedNotFoundError) as error:
        pipe.send((type(error).__name__, str(error)))
    except Exception as error:
        # The type is safe to log. The message could quote the email.
        pipe.send(("crash", type(error).__name__))
    finally:
        pipe.close()


def run_isolated(
    data: bytes,
    input_type: InputType,
    *,
    limits: Limits,
    trusted: frozenset[str],
    embedded_index: int | None,
    timeout: float,
    dns_servers: tuple[str, ...] = (),
    known: Known | None = None,
) -> AnalysisResult:
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_work,
        args=(sender, data, input_type, limits, trusted, embedded_index, dns_servers, known),
        daemon=True,
    )
    try:
        process.start()
        sender.close()
        if not receiver.poll(timeout):
            raise AnalysisTimeoutError
        try:
            status, value = receiver.recv()
        except EOFError:
            raise AnalysisCrashedError("process ended early") from None
    finally:
        if process.is_alive():
            process.join(0.5)
        if process.is_alive():
            process.kill()
            process.join()
        receiver.close()
    if status == "ok" and isinstance(value, AnalysisResult):
        return value
    if status == "NotAnEmailError":
        raise NotAnEmailError(value)
    if status == "EmbeddedNotFoundError":
        raise EmbeddedNotFoundError(value)
    raise AnalysisCrashedError(value)
