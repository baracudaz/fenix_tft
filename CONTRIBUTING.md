# Contribution guidelines

Contributing to this project should be as easy and transparent as possible, whether it's:

- Reporting a bug
- Discussing the current state of the code
- Submitting a fix
- Proposing new features

## Github is used for everything

Github is used to host code, to track issues and feature requests, as well as accept pull requests.

Pull requests are the best way to propose changes to the codebase.

1. Fork the repo and create your branch from `main`.
2. If you've changed something, update the documentation.
3. Make sure your code lints (`make lint`) and the tests pass (`make test`).
4. Test your contribution on a real thermostat if you can.
5. Issue that pull request!

## Any contributions you make will be under the MIT Software License

In short, when you submit code changes, your submissions are understood to be under the same [MIT License](http://choosealicense.com/licenses/mit/) that covers the project. Feel free to contact the maintainers if that's a concern.

## Report bugs using Github's [issues](../../issues)

GitHub issues are used to track public bugs.
Report a bug by [opening a new issue](../../issues/new/choose); it's that easy!

## Write bug reports with detail, background, and sample code

**Great Bug Reports** tend to have:

- A quick summary and/or background
- Steps to reproduce
  - Be specific!
  - Give sample code if you can.
- What you expected would happen
- What actually happens
- Notes (possibly including why you think this might be happening, or stuff you tried that didn't work)

People *love* thorough bug reports. I'm not even kidding.

## Coding style

The code is formatted and linted with [Ruff](https://docs.astral.sh/ruff/). Run `make lint` before you commit.

## Development

### Prerequisites

- Python 3.14+
- Docker + Docker Compose (optional, for running Home Assistant in a container instead of a local `.venv`)

### Quick start

```bash
make install  # Create .venv and install all dependencies
make develop  # Start Home Assistant dev server (opens browser automatically)
```

Alternatively, run Home Assistant in Docker via `docker-compose.yml`:

```bash
make docker-up    # Start Home Assistant, opens http://localhost:8123, then follows logs
make docker-down  # Stop and remove the container
```

The repository also has a dev container (`.devcontainer.json`) for Visual Studio Code, which starts a stand-alone Home Assistant with the included [`configuration.yaml`](./config/configuration.yaml).

### Common tasks

| Command | Description |
| --------- | ------------- |
| `make install` | Create `.venv` and install all dependencies (incl. test extras) |
| `make develop` | Start HA dev server from `.venv`, opens `http://localhost:8123` |
| `make docker-up` | Start Home Assistant in Docker via `docker-compose.yml`, opens browser, follows logs |
| `make docker-down` | Stop and remove the Docker container |
| `make docker-logs` | Re-attach to follow Home Assistant container logs |
| `make docker-restart` | Restart the container, then follow recent logs |
| `make lint` | Format and lint code with Ruff |
| `make test` | Run all tests |
| `make translations` | Check translation files against `translations/en.json` |
| `make clean` | Remove cache files and build artifacts |

### Translations

This integration follows the Home Assistant custom integration translation model.

- `custom_components/fenix_tft/translations/en.json` is the English source used by Home Assistant at runtime
- Additional locale files in `custom_components/fenix_tft/translations/` should stay aligned with `en.json`
- `make translations` runs the repository check script and reports missing or extra translation keys

## License

By contributing, you agree that your contributions will be licensed under its MIT License.
