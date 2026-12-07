import asyncio
from datetime import datetime, timedelta, timezone

from myPyllant.api import MyPyllantAPI

from custom_components.mypyllant.const import DOMAIN


async def test_parallel_refresh_session_refreshes_token_once(
    hass, mocked_api: MyPyllantAPI, daily_data_coordinator_mock
):
    system_coordinator = hass.data[DOMAIN][daily_data_coordinator_mock.entry.entry_id][
        "system_coordinator"
    ]
    mocked_api.oauth_session_expires = datetime.now(timezone.utc)
    release = asyncio.Event()
    calls = 0

    async def refresh_token():
        nonlocal calls
        calls += 1
        await release.wait()
        mocked_api.oauth_session_expires = datetime.now(timezone.utc) + timedelta(
            hours=1
        )

    mocked_api.refresh_token = refresh_token  # type: ignore[method-assign]

    first = asyncio.create_task(system_coordinator._refresh_session())
    second = asyncio.create_task(daily_data_coordinator_mock._refresh_session())
    # asyncio.sleep is mocked in conftest, so yield to the loop with futures instead
    loop = asyncio.get_running_loop()
    for _ in range(10):
        future = loop.create_future()
        loop.call_soon(future.set_result, None)
        await future
    release.set()
    await asyncio.gather(first, second)

    assert calls == 1
    await mocked_api.aiohttp_session.close()
