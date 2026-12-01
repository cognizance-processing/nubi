"""Dev-only email previews: same templates as the real sends; off in production."""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.errors import AppError
from app.routes import email_previews

USER = {"id": "00000000-0000-0000-0000-000000000001", "email": "dev@example.com"}


@pytest.fixture
def env(monkeypatch):
    def _set(value: str) -> None:
        monkeypatch.setenv("ENV", value)
        get_settings.cache_clear()

    yield _set
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_lists_both_templates(env):
    env("development")
    ids = [p["id"] for p in await email_previews.list_previews(_user=USER)]
    assert ids == ["password_reset", "org_invite"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "preview_id,path", [("password_reset", "/reset-password#token="), ("org_invite", "/invite/")]
)
async def test_preview_has_subject_html_and_text_with_link(env, preview_id, path):
    env("development")
    out = await email_previews.get_preview(preview_id, _user=USER)
    link = f"{get_settings().FRONTEND_URL.rstrip('/')}{path}"
    assert out["subject"]
    assert f'href="{link}' in out["html"]
    assert link in out["text"]


@pytest.mark.asyncio
async def test_invite_preview_escapes_sample_org_name(env):
    env("development")
    out = await email_previews.get_preview("org_invite", _user=USER)
    assert "Acme Analytics &amp; Reporting International" in out["html"]
    assert "Acme Analytics & Reporting International" in out["text"]
    assert "as an admin" in out["text"]


@pytest.mark.asyncio
async def test_preview_inlines_logo_as_data_url(env):
    env("development")
    out = await email_previews.get_preview("password_reset", _user=USER)
    assert 'src="data:image/png;base64,' in out["html"]
    assert "cid:" not in out["html"]


@pytest.mark.asyncio
async def test_unknown_preview_is_404(env):
    env("development")
    with pytest.raises(AppError) as exc:
        await email_previews.get_preview("nope", _user=USER)
    assert exc.value.status == 404


@pytest.mark.asyncio
async def test_off_in_production(env):
    env("production")
    for call in (
        email_previews.list_previews(_user=USER),
        email_previews.get_preview("password_reset", _user=USER),
    ):
        with pytest.raises(AppError) as exc:
            await call
        assert exc.value.status == 404
