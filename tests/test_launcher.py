import socket

from fragclip import launcher


def test_pick_port_skips_busy_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]
        assert launcher.port_free("127.0.0.1", port) is False
        chosen = launcher.pick_port("127.0.0.1", port)
        assert chosen != port and chosen > port
        assert launcher.port_free("127.0.0.1", chosen) is True


def test_port_free_for_unused_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert launcher.port_free("127.0.0.1", port) is True
    assert launcher.port_free("127.0.0.1", 0) is False
