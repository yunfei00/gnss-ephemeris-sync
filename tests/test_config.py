from app import config

def test_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(config,"CONFIG",tmp_path/"config.json")
    settings = config.Settings(directory="test",url="https://example.com/nav.gz",verify=False,interval=60)
    settings.save()
    assert config.Settings.load() == settings
