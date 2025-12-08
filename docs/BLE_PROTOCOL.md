# G1 BLE Protocol Reference

Technical specification for Even Realities G1 smart glasses Bluetooth Low Energy communication.

## BLE Service

The G1 glasses use Nordic UART Service (NUS) for bidirectional communication.

| UUID | Name | Direction |
|------|------|-----------|
| `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` | Service | - |
| `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` | TX Characteristic | Host -> Glasses (write) |
| `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` | RX Characteristic | Glasses -> Host (notify) |

## Device Discovery

G1 devices advertise with names matching pattern `G1_XXXXXX_L` (left lens) and `G1_XXXXXX_R` (right lens). The 6-character ID is shared between paired lenses.

- **Right lens**: Contains microphone, primary for audio
- **Left lens**: Display only
- Both lenses receive display commands simultaneously

## Command Reference

### Core Commands

| Command | Hex | Description |
|---------|-----|-------------|
| `CMD_INIT_AI_MODE` | `0x4D` | Initialize AI mode (required before mic enable) |
| `CMD_TEXT_DISPLAY` | `0x4E` | Display text on HUD |
| `CMD_HEARTBEAT` | `0x25` | Connection keep-alive |

### Image Commands

| Command | Hex | Description |
|---------|-----|-------------|
| `CMD_IMAGE_DATA` | `0x15` | Image data packet |
| `CMD_IMAGE_FINISH` | `0x20` | End image transmission |
| `CMD_IMAGE_CRC` | `0x16` | CRC32 verification |

### Microphone Commands

| Command | Hex | Description |
|---------|-----|-------------|
| `CMD_MIC_CONTROL` | `0x0E` | Enable (`0x01`) / Disable (`0x00`) mic |
| `CMD_MIC_DATA` | `0xF1` | Audio data from glasses (RX only) |

### Gesture Events (RX)

| Command | Hex | Gesture |
|---------|-----|---------|
| `CMD_GESTURE` | `0xF5` | Gesture event container |
| - | `0x00` | Double tap |
| - | `0x01` | Single tap |
| - | `0x17` | Long press start (temple hold) |
| - | `0x18` | Long press end (temple release) |
| - | `0x24` | Long press end (alternate) |

## Packet Structures

### Text Display Packet

```
Offset  Size  Field
------  ----  -----
0       1     Command (0x4E)
1       1     Sequence number (0-255)
2       1     Total packets
3       1     Packet index
4       1     Screen status
5       1     X position
6       1     Y position
7       1     Page number
8       1     Max pages
9+      var   UTF-8 text data
```

**Screen Status Byte:**
- `0x71` = `SCREEN_TEXT_SHOW | SCREEN_NEW_CONTENT` - Display text without triggering AI mode
- Upper nibble `0x70` = Simple text display mode
- Lower nibble `0x01` = Clear screen and show new content

**Warning:** Status values `0x30`, `0x40`, `0x50` trigger AI listening mode. Always use `0x71`.

### Heartbeat Packet

```
Offset  Size  Field
------  ----  -----
0       1     Command (0x25)
1       1     0x06
2       1     0x00
3       1     Sequence number
4       1     0x04
5       1     Sequence number (repeated)
```

Send every 5 seconds to maintain connection.

### Image Transmission

**1. Address Header (first packet only):**
```
0x00, 0x1C, 0x00, 0x00
```

**2. Data Packets:**
```
Offset  Size  Field
------  ----  -----
0       1     Command (0x15)
1       1     Packet index (0-255)
2-5     4     Address (first packet) / Data continues
6+      var   Image data (max 194 bytes per packet)
```

**3. Finish Command:**
```
0x20, 0x0D, 0x0E
```

**4. CRC Verification:**
```
Offset  Size  Field
------  ----  -----
0       1     Command (0x16)
1-4     4     CRC32 (little-endian)
```

CRC32 is calculated over address header + all image data using `zlib.crc32()`.

### Audio Data Packet (RX)

```
Offset  Size  Field
------  ----  -----
0       1     Command (0xF1)
1       1     Sequence number
2+      198   Audio data (10 LC3 frames)
```

Total packet size: 200 bytes = 10 frames x 20 bytes/frame

## Display Specifications

| Property | Value |
|----------|-------|
| Resolution | 576 x 136 pixels |
| Color depth | 1-bit (monochrome) |
| Format | BMP |
| Max text length | ~250 characters |
| Packet size | 194 bytes max |

## Audio Specifications

| Property | Value |
|----------|-------|
| Codec | LC3 |
| Sample rate | 16000 Hz |
| Frame duration | 10 ms |
| Frame size | 20 bytes |
| Frames per packet | 10 |
| Packet size | 200 bytes |

### LC3 Decoding Pipeline

1. Receive 200-byte BLE notification
2. Skip command byte and sequence byte
3. Split remaining 198 bytes into 10 frames (20 bytes each)
4. Decode each frame with LC3 decoder
5. Output: 16-bit PCM at 16kHz

## Connection Timing

| Parameter | Value |
|-----------|-------|
| Scan timeout | 10 seconds |
| Connect timeout | 20 seconds |
| Max connect retries | 3 |
| Heartbeat interval | 5 seconds |

## Response Codes

Mic enable responses (received after `0x0E` command):

| Code | Meaning |
|------|---------|
| `0xC9` | Success |
| `0xCA` | Failed (AI mode not initialized) |

## Example Flows

### Display Text
```
1. Build packet: [0x4E, seq, 1, 0, 0x71, 0, 0, 0, 1, ...text...]
2. Write to TX characteristic on both lenses
3. Wait for ACK (response=True)
```

### Enable Microphone
```
1. Send AI mode init: [0x4D, 0x01] to right lens
2. Send mic enable: [0x0E, 0x01] to right lens
3. Subscribe to RX notifications
4. Process 0xF1 packets as LC3 audio
```

### Send Image
```
1. Prepare 576x136 1-bit BMP
2. Send address header: [0x00, 0x1C, 0x00, 0x00]
3. Send data packets: [0x15, idx, ...data...]
4. Send finish: [0x20, 0x0D, 0x0E]
5. Send CRC: [0x16, crc_b0, crc_b1, crc_b2, crc_b3]
```
