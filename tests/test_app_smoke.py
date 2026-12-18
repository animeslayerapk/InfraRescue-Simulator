from pathlib import Path

from streamlit.testing.v1 import AppTest

APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


def test_app_renders_without_exceptions():
    app = AppTest.from_file(APP_PATH, default_timeout=45).run()
    assert len(app.exception) == 0


def test_user_can_switch_incident_scenario():
    app = AppTest.from_file(APP_PATH, default_timeout=45).run()
    # Main-page remediation selector is listed before the sidebar scenario selector.
    app.selectbox[1].set_value("02 · DNS failure").run()
    assert len(app.exception) == 0
    assert any("stale DNS record" in item.value for item in app.markdown if hasattr(item, "value"))
