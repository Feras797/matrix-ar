# Contributing to Matrix-AR

Guidelines for contributing to the project.

## Getting Started

1. Fork the repository
2. Clone your fork: `git clone https://github.com/YOUR_USERNAME/matrix-ar.git`
3. Create a branch: `git checkout -b feature/your-feature`
4. Install dev dependencies: `pip install -e ".[dev]"`

## Development Setup

```bash
# Full installation
pip install -e ".[all]"

# Environment variables
export ELEVEN_LABS_API=your_key
export ANTHROPIC_API_KEY=your_key
export GOOGLE_MAPS_API_KEY=your_key
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for detailed setup instructions.

## Code Style

- Python 3.10+ type hints
- Line length: 100 characters
- Linting: `ruff check matrix_ar`
- Type checking: `mypy matrix_ar`
- Formatting: `ruff format matrix_ar`

## Commit Messages

```
feat: add spotify integration
fix: resolve BLE connection timeout
docs: update protocol documentation
refactor: extract audio processing
test: add transcription tests
chore: update dependencies
```

## Pull Request Process

1. Ensure tests pass: `pytest`
2. Ensure linting passes: `ruff check .`
3. Ensure type checking passes: `mypy matrix_ar`
4. Update documentation if needed
5. Add tests for new functionality
6. Create PR with clear description

## Testing

```bash
pytest                          # All tests
pytest --cov=matrix_ar          # With coverage
pytest tests/test_connection.py # Specific file
```

## Adding Integrations

To add a new MCP server integration:

1. Create server in `claude_agent_app/` (e.g., `spotify_server.py`)
2. Follow existing patterns (see `google_places.py`)
3. Add wrapper in `claude_agent_app/anthropic_agent/mcp_wrapper.py`
4. Document in `docs/AGENT_INTEGRATION.md`

## Reporting Issues

Include:
- Python version
- Operating system
- G1 glasses firmware (if known)
- Steps to reproduce
- Error messages/logs

## Questions

Open an issue for questions about contributions.
