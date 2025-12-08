# Changelog

All notable changes to Jarvis AR will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2025-12-05

### Added

- Initial release of Jarvis AR
- BLE connection management for G1 glasses (both lenses)
- Text display on glasses HUD
- Image/BMP rendering and transmission
- Live speech-to-text transcription via ElevenLabs
  - G1 microphone support (LC3 decoding)
  - Local computer microphone support
- Jarvis voice-activated mode with Claude AI integration
- Interactive CLI with commands:
  - `/jarvis` - Voice assistant mode
  - `/live` - G1 mic transcription
  - `/live-local` - Computer mic transcription
  - `/img` - Image display
  - `/clear` - Clear display
  - `/status` - Connection status
- Modular architecture with separate packages:
  - `core` - BLE connection and protocol
  - `audio` - Microphone and transcription
  - `agent` - Claude AI integration
- Integration scaffolding for:
  - Weather (NWS API)
  - Calendar (Google Calendar)
  - Transit (HERE API)
  - Location services
- Full type hints (Python 3.10+)
- Modern Python packaging with pyproject.toml
