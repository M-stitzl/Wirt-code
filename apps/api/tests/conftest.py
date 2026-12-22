def pytest_configure(config):
    config.addinivalue_line("markers", "live: ruft echte Datenquellen auf (Netz und API-Key nötig)")
