* Use uv for dependency management and executing commands
* Ensure prek is installed for pre-commit hooks and running tests: `uv run prek install`
* After changing files, run `uv run prek --skip pytest --files ...` for linting and code formatting (drop in for pre-commit)
* When creating a ticket or PR, add a disclaimer that explains what AI was used for in the process
* When entities are added or renamed, or after a major Home Assistant update, regenerate the dashboard screenshot in the docs
  with `uv run --no-sync python scripts/update_dashboard_screenshot.py` (needs Docker, Chromium and `../myPyllant`) and
  check the result in `docs/docs/assets/default-dashboard.png`
