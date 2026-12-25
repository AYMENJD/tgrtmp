"""The server that receives the stream key has to be the one it claims."""

import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("openssl") is None or sys.platform == "win32",
    reason="needs the openssl command",
)

CONNECT = """
import sys, tgrtmp._core as core
try:
    core.connect(sys.argv[1], "key", verify_tls=sys.argv[2] == "1",
                 connect_timeout=5, command_timeout=5)
except RuntimeError as error:
    print(error)
"""


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    """An authority, and what it signed for each of these names."""
    path = tmp_path_factory.mktemp("tls")

    def openssl(*args):
        subprocess.run(
            ["openssl", *args], cwd=path, check=True, capture_output=True, timeout=20
        )

    openssl(
        *("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key"),
        *("-out", "ca.pem", "-days", "2", "-subj", "/CN=Test authority"),
    )
    names = {
        "right": "DNS:localhost",
        "wrong": "DNS:elsewhere.example",
        "ip": "IP:127.0.0.1",
    }
    for name, subject in names.items():
        (path / "san").write_text(f"subjectAltName={subject}")
        openssl(
            *("req", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key"),
            *("-out", "request", "-subj", "/CN=server"),
        )
        openssl(
            *("x509", "-req", "-in", "request", "-CA", "ca.pem", "-CAkey", "ca.key"),
            *(
                "-CAcreateserial",
                "-days",
                "2",
                "-extfile",
                "san",
                "-out",
                f"{name}.pem",
            ),
        )
    return path


def attempt(certificates, name, host, verify=True, trusted=True):
    """Whether the client went on to speak RTMP, and the error it gave."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificates / f"{name}.pem", certificates / f"{name}.key")
    spoke = []

    def serve(listener):
        try:
            raw, _ = listener.accept()
            with raw, context.wrap_socket(raw, server_side=True) as stream:
                spoke.append(bool(stream.recv(1)))
        except OSError:
            pass  # Refused, as SSLError.

    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(5)
        server = threading.Thread(target=serve, args=(listener,))
        server.start()
        url = f"rtmps://{host}:{listener.getsockname()[1]}/live"
        env = dict(os.environ)
        if trusted:
            env["SSL_CERT_FILE"] = str(certificates / "ca.pem")
        client = subprocess.run(
            [sys.executable, "-c", CONNECT, url, "1" if verify else "0"],
            cwd=certificates,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        server.join(10)
    assert client.returncode == 0, client.stderr
    return spoke == [True], client.stdout


@pytest.mark.parametrize("name, host", [("right", "localhost"), ("ip", "127.0.0.1")])
def test_a_certificate_of_the_server_is_accepted(certificates, name, host):
    spoke, _ = attempt(certificates, name, host)
    assert spoke


@pytest.mark.parametrize("name, host", [("wrong", "localhost"), ("right", "127.0.0.1")])
def test_a_trusted_certificate_of_another_server_is_refused(certificates, name, host):
    spoke, error = attempt(certificates, name, host)
    assert not spoke
    assert "could not be verified" in error and "mismatch" in error


def test_an_unknown_authority_is_refused(certificates):
    spoke, error = attempt(certificates, "right", "localhost", trusted=False)
    assert not spoke
    assert "could not be verified" in error


def test_the_verification_can_be_turned_off(certificates):
    spoke, _ = attempt(certificates, "wrong", "localhost", verify=False, trusted=False)
    assert spoke
