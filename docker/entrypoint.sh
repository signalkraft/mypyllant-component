#!/bin/bash

set -e

# config contains a basic HA setup and HACS
PYTHON_LIB_DIR="$(python -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")"
rm -rf /config/custom_components
tar zxvf /tmp/config.tar.gz -C /
apk add --update envsubst
envsubst < /config/.storage/core.config_entries.template > /config/.storage/core.config_entries
# Copies custom component and library into docker (to avoid permission of mounting volumes directly)
rm -rf "$PYTHON_LIB_DIR"/myPyllant "$PYTHON_LIB_DIR"/mypyllant-*.dist-info
cp -r /tmp/myPyllant "$PYTHON_LIB_DIR"
mkdir -p /config/custom_components
cp -r /tmp/mypyllant-component /config/custom_components/mypyllant
# Don't let HA replace the local library with the released version from the manifest
/init python -m homeassistant --config /config --skip-pip-packages myPyllant
