# API Reference

Public API for the Matrix-AR SDK.

## matrix_ar.core.connection

### Classes

#### G1Device
```python
@dataclass
class G1Device:
    name: str      # Device name (e.g., "G1_ABC123_R")
    address: str   # BLE address
    side: str      # "left" or "right"
```

#### G1DevicePair
```python
@dataclass
class G1DevicePair:
    device_id: str           # Shared ID between lenses
    left: G1Device | None
    right: G1Device | None
```

#### G1Connection
```python
@dataclass
class G1Connection:
    right_client: BleakClient | None
    left_client: BleakClient | None
```

**Properties:**
- `is_connected: bool` - True if at least one lens connected
- `right_connected: bool` - Right lens connection status
- `left_connected: bool` - Left lens connection status

**Methods:**
```python
def set_notification_handler(handler: Callable) -> None
async def write(data: bytes, response: bool = True) -> None
async def write_right(data: bytes, response: bool = True) -> None
async def write_left(data: bytes, response: bool = True) -> None
async def disconnect() -> None
```

### Functions

```python
async def scan_g1_devices(timeout: int = 10) -> dict[str, G1DevicePair]
```
Scan for G1 devices. Returns dict mapping device IDs to pairs.

```python
async def connect_to_device(
    device: G1Device,
    notification_handler: Callable | None = None,
    max_retries: int = 3,
) -> BleakClient | None
```
Connect to single lens with retry logic.

```python
async def connect_to_pair(
    pair: G1DevicePair,
    notification_handler: Callable | None = None,
) -> G1Connection
```
Connect to both lenses. Returns connection with both clients.

---

## matrix_ar.core.display

### Functions

```python
async def send_text(connection: G1Connection, text: str) -> None
```
Send text to glasses HUD. Automatically clears previous content.

```python
async def clear_screen(connection: G1Connection) -> None
```
Clear the display.

```python
def load_bmp_file(filepath: str | Path) -> bytes | None
```
Load BMP file from disk.

```python
def render_text_to_bmp(text: str, font_size: int = 14) -> bytes
```
Render text to 576x136 1-bit BMP.

```python
async def send_image(
    connection: G1Connection,
    bmp_data: bytes,
    speed_mode: Literal["normal", "fast", "turbo"] = "normal",
) -> bool
```
Send BMP image to glasses.

Speed modes:
| Mode | Delay | Parallel | Response | Reliability |
|------|-------|----------|----------|-------------|
| normal | 10ms | No | Yes | Highest |
| fast | 5ms | Yes | Yes | Medium |
| turbo | 2ms | Yes | No | Lowest |

```python
def filter_for_glasses(text: str, max_length: int = 250) -> str
```
Filter text to printable ASCII and truncate.

---

## matrix_ar.core.protocol

### Functions

```python
def get_next_seq() -> int
```
Get next sequence number (0-255, auto-incrementing).

```python
def build_text_packet(
    text: str,
    seq: int | None = None,
    status: int = 0x71,
    page: int = 0,
    max_pages: int = 1,
) -> bytes
```
Build text display packet.

```python
def build_heartbeat_packet(seq: int) -> bytes
```
Build heartbeat packet.

```python
def calculate_crc32(data: bytes) -> int
```
Calculate CRC32 for image verification.

```python
async def send_heartbeat(connection: G1Connection, seq: int) -> None
```
Send heartbeat to both lenses.

---

## matrix_ar.audio.microphone

### Functions

```python
async def send_ai_mode_init(connection: G1Connection) -> None
```
Initialize AI mode. **Must be called before enabling mic.**

```python
async def enable_mic(connection_or_client: G1Connection | BleakClient) -> None
```
Enable microphone (right lens only).

```python
async def disable_mic(connection_or_client: G1Connection | BleakClient) -> None
```
Disable microphone.

### Classes

#### AudioBuffer
```python
class AudioBuffer:
    def __init__(self, maxsize: int = 1000)
```

Thread-safe audio buffer for microphone data.

**Methods:**
```python
def put_nowait(data: bytes) -> None    # Non-blocking add
async def get(timeout: float = 0.5) -> bytes | None  # Get with timeout
def clear() -> None                     # Clear buffer
```

**Properties:**
- `empty: bool` - Check if buffer is empty

---

## matrix_ar.audio.transcription

### Type Aliases

```python
TranscriptionCallback = Callable[[str, bool], Awaitable[None]]
# (text, is_final) -> callback when transcript received
```

### Classes

#### BaseTranscriber (ABC)
```python
class BaseTranscriber:
    def __init__(self, callback: TranscriptionCallback)
    async def start() -> None  # Abstract
    def stop() -> None
    @property
    def is_stopped() -> bool
```

#### ElevenLabsTranscriber
```python
class ElevenLabsTranscriber(BaseTranscriber):
    def __init__(
        self,
        callback: TranscriptionCallback,
        audio_buffer: AudioBuffer,
    )
```

Transcription for G1 microphone. Decodes LC3 audio and streams to ElevenLabs.

**Environment:** Requires `ELEVEN_LABS_API` environment variable.

#### LocalMicTranscriber
```python
class LocalMicTranscriber(BaseTranscriber):
    def __init__(self, callback: TranscriptionCallback)
```

Transcription using computer microphone.

**Dependencies:** Requires `sounddevice` package.

---

## matrix_ar.agent.claude

### Functions

```python
def build_tool_schema(tools: list[Callable]) -> list[dict[str, Any]]
```
Convert Python callables to OpenAI-compatible tool schema.

```python
async def invoke_claude_agent(
    user_message: str,
    tools: list[Callable] | None = None,
    system_instruction: str | None = None,
    model: str = "anthropic/claude-sonnet-4-20250514",
    max_tokens: int = 4096,
) -> str
```
Send message to Claude and get response. Handles tool calls automatically.

**Environment:** Requires `ANTHROPIC_API_KEY` environment variable.

---

## matrix_ar.tools

Tools are conditionally available based on `GOOGLE_MAPS_API_KEY` environment variable.

### Functions

```python
def get_available_tools() -> list[Callable]
```
Returns list of available tools (empty if no API key).

### Air Quality

```python
async def get_air_quality(location: str) -> str
```
Get AQI, pollutants, health advice. Location can be address or "lat,lng".

### Pollen

```python
async def get_pollen_forecast(location: str, days: int = 1) -> str
```
Get pollen levels for 1-5 days.

### Places

```python
async def find_nearby_places(
    location: str,
    place_type: str,
    radius: int = 5000
) -> str
```
Find places by type: restaurant, cafe, pharmacy, hospital, atm, gas_station, supermarket.

```python
async def search_places(query: str, location: str | None = None) -> str
```
Text search for places.

```python
async def get_place_details(place_name: str, location: str | None = None) -> str
```
Get hours, phone, rating, website for a place.

### Directions

```python
async def get_transit_directions(
    origin: str,
    destination: str,
    mode: str = "transit"
) -> str
```
Step-by-step directions. Modes: transit, driving, walking, bicycling.

```python
async def get_distance(
    origin: str,
    destination: str,
    mode: str = "driving"
) -> str
```
Distance and travel time between locations.

---

## Constants

Key constants from `matrix_ar.constants`:

```python
# BLE
UART_SERVICE_UUID = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
UART_TX_CHAR_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
UART_RX_CHAR_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"

# Display
DISPLAY_WIDTH = 576
DISPLAY_HEIGHT = 136
MAX_DISPLAY_LENGTH = 250

# Timing
SCAN_TIMEOUT = 10
CONNECT_TIMEOUT = 20.0
HEARTBEAT_INTERVAL = 5

# Audio
LC3_SAMPLE_RATE = 16000
LC3_FRAME_DURATION_US = 10000
LC3_FRAME_SIZE = 20
```
