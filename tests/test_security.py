"""Regression tests for account identity and diagnostics redaction."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from meridian_energy import Account, TokenSet
from meridian_energy.errors import MeridianApiError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.meridian_energy.const import DOMAIN
from custom_components.meridian_energy.diagnostics import (
    async_get_config_entry_diagnostics,
)

FLOW = "custom_components.meridian_energy.config_flow"
EMAIL = "customer@example.com"
ACCOUNT = "A-ORIGINAL"
ICP = "0000000000EXAMP"


def _tokens(name: str) -> TokenSet:
    return TokenSet(
        f"id-{name}", f"refresh-{name}", datetime.now(UTC) + timedelta(hours=1)
    )


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=f"Meridian Energy ({ICP})",
        unique_id=ACCOUNT,
        data={
            "email": EMAIL,
            "account_number": ACCOUNT,
            "tokens": _tokens("old").to_dict(),
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _reauth(hass: HomeAssistant, entry: MockConfigEntry, numbers: list[str]):
    auth = MagicMock(tokens=_tokens("new"))
    auth.request_otp = AsyncMock(return_value="journey")
    auth.verify_otp = AsyncMock()
    api = MagicMock()
    api.get_accounts = AsyncMock(return_value=[Account(number=n) for n in numbers])
    with (
        patch(f"{FLOW}.MeridianEnergyAuth", return_value=auth),
        patch(f"{FLOW}.MeridianEnergyApi", return_value=api),
        patch("custom_components.meridian_energy.async_setup_entry", return_value=True),
    ):
        result = await entry.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"otp": "123456"}
        )
        await hass.async_block_till_done()
    return result


async def test_reauth_keeps_the_tracked_account(hass: HomeAssistant) -> None:
    """A login with several accounts renews the entry without a picker."""
    entry = _entry(hass)

    result = await _reauth(hass, entry, ["A-OTHER", ACCOUNT])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["account_number"] == ACCOUNT
    assert entry.data["tokens"]["refresh_token"] == "refresh-new"


async def test_reauth_rejects_a_different_account(hass: HomeAssistant) -> None:
    """The entry is untouched when the login lacks its account."""
    entry = _entry(hass)

    result = await _reauth(hass, entry, ["A-OTHER"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert entry.data["account_number"] == ACCOUNT
    assert entry.data["tokens"]["refresh_token"] == "refresh-old"


async def test_diagnostics_do_not_identify_the_account(hass: HomeAssistant) -> None:
    """Nothing in a diagnostics download identifies the customer or property."""
    entry = _entry(hass)
    entry.runtime_data = SimpleNamespace(
        data=None,
        last_update_success=False,
        last_exception=MeridianApiError(f"No access to {ACCOUNT}"),
        update_interval=timedelta(hours=3),
        account_number=ACCOUNT,
    )

    dump = str(await async_get_config_entry_diagnostics(hass, entry))

    for secret in (EMAIL, ACCOUNT, ICP, "id-old", "refresh-old"):
        assert secret not in dump
    assert "MeridianApiError" in dump
