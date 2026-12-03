from src.config import ke24_runtime_paths as paths
from src.privacy import hmac_key


def test_runtime_opt_in(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, 'ROOT', tmp_path)
    monkeypatch.setattr(hmac_key, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setenv('KE24_LOCAL_RUNTIME', '1')
    monkeypatch.delenv('KE24_HMAC_KEY_FILE', raising=False)
    key = tmp_path / 'runtime/secrets/ke24_hmac_dev.key'
    key.parent.mkdir(parents=True)
    key.write_text('ab' * 32)
    assert hmac_key.load_hmac_key_from_environment() == bytes.fromhex('ab' * 32)
    assert paths.forbidden_private_path(tmp_path / 'config/key', tmp_path)
    monkeypatch.delenv('KE24_LOCAL_RUNTIME')
    assert paths.forbidden_private_path(key, tmp_path)
