"""Tests für core.health — check_device + tcp_probe."""

from __future__ import annotations

import socket
import subprocess
import threading
from unittest.mock import patch

import httpx

from opn_cockpit.core.health import (
    HEALTH_ENDPOINT,
    HealthResult,
    check_device,
    icmp_probe,
    tcp_probe,
)
from opn_cockpit.core.http_client import HttpClient, HttpTarget, HttpTuning


def _client_with_handler(handler) -> tuple[HttpClient, HttpTarget]:  # type: ignore[no-untyped-def]
    transport = httpx.MockTransport(handler)
    target = HttpTarget(host="opn-lab", port=443, verify=False)
    client = HttpClient(
        targets=[target],
        tuning=HttpTuning(retry_count=0),
        transport=transport,
        sleep=lambda _delay: None,
    )
    return client, target


class TestCheckDevice:
    def test_returns_ok_on_200(self) -> None:
        def ok(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"some": "menu"})

        client, target = _client_with_handler(ok)
        result = check_device(client, target, "k", "s")
        assert isinstance(result, HealthResult)
        assert result.is_ok
        assert result.reachable
        assert result.authenticated

    def test_401_results_in_no_auth(self) -> None:
        def auth_fail(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"message": "nope"})

        client, target = _client_with_handler(auth_fail)
        result = check_device(client, target, "k", "s")
        assert result.reachable
        assert not result.authenticated
        assert not result.is_ok

    def test_network_failure_results_in_unreachable(self) -> None:
        def boom(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline")

        client, target = _client_with_handler(boom)
        # ICMP-Probe muss negativ sein damit der Branch "asymmetrisch/Port zu"
        # nicht greift — wir wollen hier den klassischen "Box down"-Pfad.
        with patch("opn_cockpit.core.health.icmp_probe", return_value=False):
            result = check_device(client, target, "k", "s")
        assert not result.reachable
        assert not result.authenticated

    def test_connect_timeout_with_ping_ok_classified_as_port_blocked(self) -> None:
        """Asymmetric-Path-Diagnose: ICMP geht, TCP nicht -> Layer-4-Block."""

        def boom(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timed out")

        client, target = _client_with_handler(boom)
        with patch("opn_cockpit.core.health.icmp_probe", return_value=True):
            result = check_device(client, target, "k", "s")
        # Host gilt als erreichbar (ICMP-Antwort), aber NOT ok weil Port zu.
        assert result.reachable is True
        assert result.authenticated is False
        assert "Port" in result.summary
        assert "Ping" in result.summary or "ping" in result.summary

    def test_connect_timeout_without_ping_remains_unreachable(self) -> None:
        def boom(_req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timed out")

        client, target = _client_with_handler(boom)
        with patch("opn_cockpit.core.health.icmp_probe", return_value=False):
            result = check_device(client, target, "k", "s")
        assert result.reachable is False
        assert result.authenticated is False
        assert "nicht erreichbar" in result.summary

    def test_5xx_results_in_no_auth_safely(self) -> None:
        def fail(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": "internal"})

        client, target = _client_with_handler(fail)
        result = check_device(client, target, "k", "s")
        # Wir sind nicht "OK", aber das Gerät ist erreichbar.
        assert result.reachable
        assert not result.authenticated

    def test_uses_correct_endpoint(self) -> None:
        seen: list[str] = []

        def capture(req: httpx.Request) -> httpx.Response:
            seen.append(req.url.path)
            return httpx.Response(200, json={})

        client, target = _client_with_handler(capture)
        check_device(client, target, "k", "s")
        assert seen == [HEALTH_ENDPOINT]


class TestTcpProbe:
    """Tests fuer den TCP-Connect-Probe ohne HTTP/Auth.

    Wir spinnen einen lokalen Listener auf 127.0.0.1 hoch, damit der Probe
    nicht aufs externe Netzwerk angewiesen ist.
    """

    def test_returns_true_for_open_port(self) -> None:
        # Ephemeral Listener
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        # In Background-Thread accept() aufrufen, damit der Probe sauber
        # zurueckkommen kann.
        def _accept_and_close() -> None:
            conn, _ = srv.accept()
            conn.close()

        accept_thread = threading.Thread(target=_accept_and_close)
        accept_thread.start()
        try:
            assert tcp_probe("127.0.0.1", port, timeout_s=2.0) is True
        finally:
            accept_thread.join(timeout=2.0)
            srv.close()

    def test_returns_false_for_closed_port(self) -> None:
        # Wir nehmen Port 1 (privilegiert + per Default nicht offen)
        # auf einer reservierten Adresse — fast garantiert geschlossen.
        # Falls auf irgendeinem CI-Runner Port 1 doch offen sein sollte,
        # ist 65534 als Fallback unwahrscheinlich.
        assert tcp_probe("127.0.0.1", 1, timeout_s=1.0) is False

    def test_returns_false_for_unreachable_host(self) -> None:
        # 240.0.0.0/4 ist reserviert + nicht-routbar — Connect-Versuch
        # läuft in Timeout.
        assert tcp_probe("240.0.0.1", 443, timeout_s=0.5) is False

    def test_returns_false_for_dns_resolution_failure(self) -> None:
        # Garantiert nicht aufloesbarer Hostname
        assert tcp_probe("nonexistent-host-xyz.invalid", 443, timeout_s=1.0) is False

    def test_does_not_raise_on_any_error(self) -> None:
        # Heartbeat soll robust sein — kein Aufrufer will Exceptions
        # behandeln muessen.
        tcp_probe("", 443, timeout_s=0.5)
        tcp_probe("not a host name", -1, timeout_s=0.5)


class TestIcmpProbe:
    """ICMP-Probe via system ping. Robuste Faelle ohne Netz-Abhaengigkeit."""

    def test_empty_host_returns_false(self) -> None:
        assert icmp_probe("", timeout_s=0.5) is False

    def test_unreachable_returns_false(self) -> None:
        # Ohne echtes Netz: Bis 15.12.2026 pingte der Test 240.0.0.1 wirklich an,
        # und am 02.12. antwortete die Adresse auf den GitHub-Runnern (dreimal rot).
        # Geprueft wird die Zuordnung "ping endet mit Fehlercode -> False".
        keine_antwort = subprocess.CompletedProcess(args=[], returncode=1)
        with patch("opn_cockpit.core.health.subprocess.run", return_value=keine_antwort) as run:
            assert icmp_probe("240.0.0.1", timeout_s=1.0) is False
        assert run.call_args.args[0][-1] == "240.0.0.1"

    def test_timeout_returns_false(self) -> None:
        with patch(
            "opn_cockpit.core.health.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="ping", timeout=2.0),
        ):
            assert icmp_probe("240.0.0.1", timeout_s=1.0) is False

    def test_loopback_returns_true(self) -> None:
        # 127.0.0.1 sollte immer antworten — sowohl unter Windows als
        # auch unter Linux/BSD. Wenn das mal scheitert (zB CI ohne
        # ping-binary), ist's eine Umgebungs-Aussage, nicht ein Bug.
        assert icmp_probe("127.0.0.1", timeout_s=2.0) is True

    def test_does_not_raise_on_subprocess_failure(self) -> None:
        # Erzwinge OSError beim subprocess.run
        with patch("opn_cockpit.core.health.subprocess.run", side_effect=OSError):
            assert icmp_probe("127.0.0.1", timeout_s=0.5) is False
