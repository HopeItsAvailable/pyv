# pyv

Dead-simple, cross-platform Python virtual environment CLI powered by [`uv`](https://docs.astral.sh/uv/), with automatic offline wheel-cache fallback.

- **Zero dependencies:** Pure Python 3.8+ standard library.
- **No manual activation:** Run `.py` scripts and `.venv` tools directly with `pyv run`.
- **Automatic offline fallback:** When a network/DNS error hits during `pyv add`, `pyv` retries automatically against your local `uv` wheel cache.
- **Cross-platform:** Works on macOS, Linux/WSL2, and Windows Git Bash (`.venv/bin/python` and `.venv/Scripts/python.exe`).

## Installation

Clone and run `./install.sh` (or pipe it directly from GitHub):

```bash
./install.sh
```

This installs `pyv` to `~/.local/bin/pyv` and checks for `uv` (installing it via the official Astral installer if missing).

### Pre-caching the offline starter pack

To pre-populate `~/.cache/uv` with common data-science and testing wheels (`numpy`, `pandas`, `scipy`, `matplotlib`, `scikit-learn`, `sortedcontainers`, `pytest`, `requests`) during installation:

```bash
./install.sh --with-offline-pack
```

The installer resolves and downloads the wheels in a temporary directory and deletes that directory immediately afterward, leaving your local `uv` cache ready for offline use.

## Commands

### `pyv init [--python <ver>] [--force]`

Create `.venv` in the current directory using `uv venv`.

```bash
pyv init
pyv init --python 3.12
pyv init --force          # recreate an existing .venv
```

If `.venv` already exists and `--force` is not passed, `pyv init` reports that `.venv` is already ready and exits `0`.

### `pyv add [--offline] <pkg>...`

Install packages into `.venv` via `uv pip install`. If `.venv` does not exist yet, `pyv add` creates it automatically.

```bash
pyv add requests pytest
pyv add --offline numpy pandas
```

- **Automatic offline fallback:** If an online install fails due to a network, DNS, or connection error, `pyv` automatically retries with `uv pip install --offline` and reports whether the install succeeded from the local `uv` cache.
- **Explicit offline mode:** Pass `--offline` to skip the network and install straight from the local `uv` cache.

### `pyv run <target> [args...]`

Run a `.py` script with `.venv`'s Python interpreter, or run an executable installed in `.venv/bin` (or `.venv/Scripts` on Windows) without activating the virtual environment.

```bash
pyv run app.py --port 8080
pyv run pytest -v
```

### `pyv list`

List packages installed in the current directory's `.venv`.

```bash
pyv list
```

### `pyv help` / `pyv --version`

```bash
pyv --help
pyv --version
```

## Requirements

- Python 3.8+
- [`uv`](https://docs.astral.sh/uv/) (automatically checked on `PATH`, `~/.local/bin/uv`, and `~/.cargo/bin/uv`)

## License

[MIT](LICENSE)
