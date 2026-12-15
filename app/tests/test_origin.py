from app.core.security.origin import host_of, is_trusted_origin


def test_origin_cases() -> None:
    allowed = ["https://sha.example", "localhost:3000"]
    assert is_trusted_origin(None, allowed)  # не браузер
    assert is_trusted_origin("https://sha.example", allowed)
    assert is_trusted_origin("http://localhost:3000", allowed)
    assert not is_trusted_origin("null", allowed)  # песочница / data:
    assert not is_trusted_origin("https://evil.example", allowed)
    assert not is_trusted_origin("не url", allowed)


def test_host_of_handles_bare_host() -> None:
    assert host_of("https://sha.example/path") == "sha.example"
    assert host_of("localhost:3100") == "localhost:3100"
