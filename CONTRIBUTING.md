# Contributing

Thanks for your interest in improving Health Agent.

## Before opening a PR

1. Keep privacy-safe defaults: no real user data, no tokens, no local absolute paths.
2. Run basic checks locally:
   - `PYTHONPYCACHEPREFIX=/tmp/ha_pyc python3 -m py_compile health_agent/*.py health_agent/connectors/*.py health_agent/delivery/*.py`
   - `python3 -m health_agent.cli --help`
3. If you add examples, place only anonymized files under `data/examples/`.

## Pull Request guidelines

- Keep scope focused and explain why the change is needed.
- Update README/docs if CLI behavior changes.
- Avoid committing generated reports or runtime artifacts.

## Security

If your change touches auth/token flows, ensure no secret is printed in logs or terminal output.
