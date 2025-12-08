# Development Guide

Setup and guidelines for contributing to Matrix-AR.

## Prerequisites

- Python 3.10+
- Bluetooth adapter (for G1 glasses)
- macOS, Linux, or Windows

## Setup

### 1. Clone Repository

```bash
git clone https://github.com/Feras797/matrix-ar.git
cd matrix-ar
```

### 2. Create Virtual Environment

```bash
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate   # Windows
```

### 3. Install Dependencies

```bash
# Core only
pip install -e .

# With all optional features
pip install -e ".[all]"

# Specific feature sets
pip install -e ".[glasses]"     # LC3 codec
pip install -e ".[agent]"       # Claude + MCP
pip install -e ".[local-mic]"   # Computer microphone
pip install -e ".[dev]"         # Testing + linting
```

### 4. Environment Variables

Create `.env` file:

```bash
ELEVEN_LABS_API=your_key
ANTHROPIC_API_KEY=your_key
GOOGLE_MAPS_API_KEY=your_key
```

## Project Structure

```
matrix-ar/
├── matrix_ar/           # Main package
│   ├── core/            # BLE + display
│   ├── audio/           # Mic + transcription
│   ├── agent/           # Claude integration
│   └── tools/           # Google API tools
├── claude_agent_app/    # MCP-based agent
├── assets/              # Sample images
├── tests/               # Test suite
├── docs/                # Documentation
└── pyproject.toml       # Project config
```

## Dependency Groups

| Group | Packages | Use Case |
|-------|----------|----------|
| core | bleak, Pillow, websockets, httpx, python-dotenv | Basic functionality |
| glasses | lc3 | G1 microphone audio decoding |
| agent | litellm, anthropic, google-adk, mcp | AI integration |
| local-mic | sounddevice, numpy | Computer microphone |
| dev | pytest, pytest-asyncio, ruff, mypy | Development |
| all | All above | Full installation |

## Running

### Interactive CLI

```bash
# Via module
python -m matrix_ar

# Via entry point (after install)
matrix-ar
```

### Agent Web Server

```bash
cd claude_agent_app
uvicorn anthropic_agent.server:app --port 8000
```

## Testing

```bash
# Run all tests
pytest

# With coverage
pytest --cov=matrix_ar

# Specific test file
pytest tests/test_connection.py

# Verbose output
pytest -v
```

Test configuration in `pyproject.toml`:
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

## Code Style

### Linting with Ruff

```bash
# Check
ruff check .

# Fix automatically
ruff check --fix .

# Format
ruff format .
```

Configuration:
```toml
[tool.ruff]
target-version = "py310"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "N", "W", "UP"]
```

### Type Checking with Mypy

```bash
mypy matrix_ar
```

Configuration:
```toml
[tool.mypy]
python_version = "3.10"
warn_return_any = true
warn_unused_ignores = true
strict = true
```

## Code Guidelines

### Async/Await

All BLE operations and network calls use async:

```python
async def my_function():
    await connection.write(data)
```

### Type Hints

Use type hints for all public functions:

```python
async def send_text(connection: G1Connection, text: str) -> None:
    ...
```

### Logging

Use module-level loggers:

```python
import logging
logger = logging.getLogger(__name__)

logger.info("Connected")
logger.error(f"Failed: {e}")
```

### Error Handling

Handle BLE disconnections gracefully:

```python
try:
    await client.write_gatt_char(UUID, data)
except Exception as e:
    logger.error(f"Write failed: {e}")
```

## Building

### Package

```bash
pip install build
python -m build
```

Output in `dist/`:
- `matrix_ar-0.1.0-py3-none-any.whl`
- `matrix_ar-0.1.0.tar.gz`

### Install from Wheel

```bash
pip install dist/matrix_ar-0.1.0-py3-none-any.whl
```

## Pull Request Checklist

- [ ] Tests pass (`pytest`)
- [ ] Linting passes (`ruff check .`)
- [ ] Type checking passes (`mypy matrix_ar`)
- [ ] Code formatted (`ruff format .`)
- [ ] Documentation updated if needed
- [ ] Changelog entry added

## Debugging

### BLE Issues

```bash
# macOS: Check Bluetooth permission
# System Preferences > Security & Privacy > Bluetooth

# Linux: Check adapter
hciconfig

# Scan for devices
python -c "import asyncio; from bleak import BleakScanner; print(asyncio.run(BleakScanner.discover()))"
```

### Logging Verbosity

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

### LC3 Decoder

LC3 requires the `lc3` package which may need compilation:

```bash
pip install lc3
# If fails, check system dependencies
```

## Architecture Notes

### Thread Safety

- `AudioBuffer` uses `asyncio.Queue` for thread-safe audio buffering
- BLE notifications run in separate threads, use `put_nowait()`
- Main loop processes with async `get()`

### Parallel Writes

Both lenses receive commands simultaneously:

```python
await asyncio.gather(
    write_to_client(right_client),
    write_to_client(left_client),
)
```

### Protocol Quirks

- Status byte `0x71` avoids triggering AI mode
- AI mode init (`0x4D`) required before mic enable
- Heartbeat every 5 seconds maintains connection
- Image CRC uses little-endian byte order
