from app.config import Settings


def test_cors_origins_parses_empty_string(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "")
    assert Settings().CORS_ORIGINS == []


def test_cors_origins_parses_single_url(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://example.vercel.app")
    assert Settings().CORS_ORIGINS == ["https://example.vercel.app"]


def test_cors_origins_parses_comma_separated_urls(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.vercel.app, https://b.com")
    assert Settings().CORS_ORIGINS == ["https://a.vercel.app", "https://b.com"]


def test_cors_origins_parses_json_array(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", '["https://a.vercel.app","http://localhost:5173"]')
    assert Settings().CORS_ORIGINS == ["https://a.vercel.app", "http://localhost:5173"]


def test_cors_origins_uses_default_when_unset(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert "http://localhost:5173" in Settings().CORS_ORIGINS
