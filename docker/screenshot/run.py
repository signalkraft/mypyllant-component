"""
Runs Home Assistant with all requests to the myVAILLANT API answered from myPyllant's test data

python run.py --prepare: configures /config for the screenshot (language, integration options, EU Data Act export)
python run.py <Home Assistant arguments>: starts Home Assistant with the mocked API
"""

import json
import os
import sys
import uuid
from pathlib import Path

import aioresponses.core
from aiohttp import ClientResponse
from myPyllant.data_act import DataActExport
from myPyllant.tests.generate_test_data import DATA_DIR
from myPyllant.tests.utils import (
    _mypyllant_aioresponses,
    load_data_act_test_data,
    load_test_data,
)

TEST_DATA = DATA_DIR / os.environ.get("MYPYLLANT_TEST_DATA", "data_act")
STORAGE = Path("/config/.storage")
# Only requests to these hosts are mocked, everything else (e.g. the Marketplace catalog) goes through
MOCKED_HOSTS = ("vaillant-group.com",)


class _StreamWriter:
    output_size = 0


class _ClientResponse(ClientResponse):
    """
    aiohttp >= 3.14.5 requires a stream writer, which aioresponses 0.7.9 doesn't pass yet
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("stream_writer", _StreamWriter())
        super().__init__(*args, **kwargs)


def load_screenshot_test_data() -> dict:
    test_data = load_test_data(TEST_DATA)
    # Anonymized test data has hashed home names, which would end up in every entity name
    for home in test_data["homes"]:
        home["homeName"] = "Home"
    return test_data


def update_storage(name: str, update) -> None:
    path = STORAGE / name
    data = json.loads(path.read_text())
    update(data["data"])
    path.write_text(json.dumps(data, indent=2))


def prepare() -> None:
    update_storage("core.config", lambda d: d.update(language="en", country="DE"))
    # Shared with the development container from docker/config.tar.gz, which would show up as a repair issue
    update_storage("core.uuid", lambda d: d.update(uuid=uuid.uuid4().hex))

    def set_options(data):
        for entry in data["entries"]:
            if entry["domain"] == "mypyllant":
                entry["options"] = {"fetch_data_act": True, "energy_source": "data_act"}

    update_storage("core.config_entries", set_options)

    # The EU Data Act portal isn't mocked, so the export is stored like a previous nightly download
    export = load_data_act_test_data(load_test_data(TEST_DATA))
    if export is not None:
        export = DataActExport.from_dict(export)
        directory = Path("/config/mypyllant")
        directory.mkdir(exist_ok=True)
        (directory / export.file_name).write_text(json.dumps(export.to_dict()))


def run() -> int:
    aioresponses.core.ClientResponse = _ClientResponse  # type: ignore[misc]
    base = _mypyllant_aioresponses()

    class Mock(base):  # type: ignore[valid-type,misc]
        async def _request_mock(self, orig_self, method, url, *args, **kwargs):
            if not any(host in str(url) for host in MOCKED_HOSTS):
                return await self.patcher.temp_original(
                    orig_self, method, url, *args, **kwargs
                )
            return await super()._request_mock(orig_self, method, url, *args, **kwargs)

    from homeassistant.__main__ import main

    with Mock(test_data=load_screenshot_test_data()):
        return main()


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare"]:
        prepare()
    else:
        sys.argv = ["hass", *sys.argv[1:]]
        sys.exit(run())
