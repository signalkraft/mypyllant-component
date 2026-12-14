#!/bin/bash
# Starts Home Assistant with the local component, mocked with myPyllant's test data (see run.py)
# Used by scripts/update_dashboard_screenshot.py, don't start this with your real credentials

set -e

PYTHON_LIB_DIR="$(python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")"
rm -rf /config/custom_components
tar zxf /tmp/config.tar.gz -C /
apk add --quiet --update envsubst
envsubst < /config/.storage/core.config_entries.template > /config/.storage/core.config_entries
rm -rf "$PYTHON_LIB_DIR"/myPyllant "$PYTHON_LIB_DIR"/mypyllant-*.dist-info
cp -r /tmp/myPyllant "$PYTHON_LIB_DIR"
mkdir -p /config/custom_components
cp -r /tmp/mypyllant-component /config/custom_components/mypyllant
# The mocks in myPyllant.tests.utils need these
pip install --quiet --disable-pip-version-check aioresponses pytest
python /screenshot/run.py --prepare
/init python /screenshot/run.py --config /config --skip-pip-packages myPyllant
