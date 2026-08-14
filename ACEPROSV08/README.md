# ACE 2 Pro - Anycubic ACE 2 Pro Driver for Klipper

A comprehensive Klipper driver for the Anycubic ACE 2 Pro multi-material
unit, for generic Klipper-based 3D printers (SOVOL SV08, Voron, and
others). This project supports the ACE 2 Pro only - the ACE Pro (1st
gen) is not supported.

## Table of Contents

- Features
- Hardware Requirements
- Installation
- Configuration
- Commands Reference
- Endless Spool Feature
- Inventory Management
- Wiring
- Credits

Base driver fork:

https://github.com/BlackFrogKok/BunnyACE

Features

- **Multi-Material Support**: Full 4-slot filament management
- **ACE 2 Pro Protocol**: protobuf frames at 230400 baud over a
  CH340/CH343 USB-to-RS485 adapter, auto-detected from /dev/serial/by-id
- **Endless Spool**: Automatic filament switching on runout
- **Persistent State**: Settings and inventory saved across restarts
- **Feed Assist**: Advanced filament feeding control
- **Runout Detection**: Dual sensor runout detection system
- **Inventory Tracking**: Material type, color, and temperature management
- **Debug Tools**: Comprehensive diagnostic commands
- **Seamless Integration**: Native Klipper integration

## Hardware Requirements

### Required Components
- **Anycubic ACE 2 Pro** multi-material unit
- **CH343 (preferred) or CH340/CH341 USB-to-RS485 adapter** wired to the
  ACE 2 Pro signal port (see Wiring below). A direct USB cable does NOT
  work with the ACE 2 Pro.
- **Filament Sensors**:
  - Extruder sensor (at splitter exit)
  - Toolhead sensor (before hotend)
- **Hotend**: Compatible with filament cutting (recommended)

### Recommended Hardware
- **Filament Splitter**: BAMBULAB-compatible splitter for MMU toolheads
- **Toolhead**: MMU-capable extruder for SV08/Voron class printers
- **Cutting Mod**: BAMBULAB-style hotend with cutter

## Installation

### 1. Clone Repository
```bash
cd ~
git clone https://github.com/szkrisz/ACEPROSV08.git
```

### 2. Create Symbolic Links
```bash
# Link the driver to Klipper extras
ln -sf ~/ACEPROSV08/extras/ace.py ~/klipper/klippy/extras/ace.py
ln -sf ~/ACEPROSV08/extras/ace2_protocol.py ~/klipper/klippy/extras/ace2_protocol.py

# Link the configuration file
ln -sf ~/ACEPROSV08/ace.cfg ~/printer_data/config/ace.cfg
```

### 3. Update Python Dependencies
```bash
# Activate Klipper virtual environment
source ~/klippy-env/bin/activate

# Update pyserial to version 4.5 or higher
pip3 install pyserial --upgrade
```

### 4. Update Printer Configuration
Add to your `printer.cfg`:
```ini
[include ace.cfg]
```

## Configuration

### Basic Configuration (ace.cfg)
```ini
[ace]
#serial: /dev/serial/by-id/usb-1a86_USB_Single_Serial_5B5F070433-if00
#feed_check_len: 100     # ACE 2 Pro feed-check pass threshold (1-255)
#feed_check_error_len: 90  # ACE 2 Pro feed-check evaluation point (1-255)
extruder_sensor_pin: ^PC2
toolhead_sensor_pin: ^PC3
feed_speed: 50
retract_speed: 50
toolchange_retract_length: 150
toolchange_load_length: 630
toolhead_sensor_to_nozzle: 10
endless_spool: True
```

The serial path is auto-detected from /dev/serial/by-id (CH340/CH343
adapter). Set `serial:` explicitly only if your adapter enumerates with
a non-standard USB id. The baud rate is fixed at 230400 for the ACE 2
Pro.

## Commands Reference

### Basic Operations
| Command | Description | Parameters |
|---------|-------------|------------|
| `ACE_CHANGE_TOOL` | Manual tool change | `TOOL=<0-3\|-1>` |
| `ACE_CHANGE_SPOOL` | Change spool (retract filament back to ACE) | `INDEX=<0-3>` |
| `ACE_FEED` | Feed filament | `INDEX=<0-3> LENGTH=<mm> [SPEED=<mm/s>]` |
| `ACE_RETRACT` | Retract filament | `INDEX=<0-3> LENGTH=<mm> [SPEED=<mm/s>]` |
| `ACE_GET_CURRENT_INDEX` | Get current slot | Returns: `-1, 0, 1, 2, 3` |

### Feed Assist
| Command | Description | Parameters |
|---------|-------------|------------|
| `ACE_ENABLE_FEED_ASSIST` | Enable feed assist | `INDEX=<0-3>` |
| `ACE_DISABLE_FEED_ASSIST` | Disable feed assist | `INDEX=<0-3>` |

### Inventory Management
| Command | Description | Parameters |
|---------|-------------|------------|
| `ACE_SET_SLOT` | Set slot info | `INDEX=<0-3> COLOR=<R,G,B> MATERIAL=<name> TEMP=<°C>` |
| `ACE_SET_SLOT` | Set slot empty | `INDEX=<0-3> EMPTY=1` |
| `ACE_QUERY_SLOTS` | Get all slots | Returns JSON |
| `ACE_SAVE_INVENTORY` | Save inventory | Manual save trigger |

### Endless Spool
| Command | Description |
|---------|-------------|
| `ACE_ENABLE_ENDLESS_SPOOL` | Enable endless spool |
| `ACE_DISABLE_ENDLESS_SPOOL` | Disable endless spool |
| `ACE_ENDLESS_SPOOL_STATUS` | Show endless spool status |

### Diagnostics
| Command | Description |
|---------|-------------|
| `ACE_TEST_RUNOUT_SENSOR` | Test sensor states |
| `ACE_DEBUG` | Debug ACE communication |
| `ACE_GET_CURRENT_INDEX` | Get currently loaded slot index |
| `ACE_GET_TEMP` | ACE 2 Pro box/PTC/environment temperatures and humidity |

### Dryer Control
| Command | Description | Parameters |
|---------|-------------|------------|
| `ACE_START_DRYING` | Start dryer | `TEMP=<°C> [DURATION=<minutes>]` |
| `ACE_STOP_DRYING` | Stop dryer | - |

## Endless Spool Feature

The endless spool feature automatically switches to the next available
filament slot when runout is detected, enabling continuous printing
across multiple spools.

### How It Works
1. **Runout Detection** -> Immediate response (no delay)
2. **Disable Feed Assist** -> Stop feeding from empty slot
3. **Switch Filament** -> Feed from next available slot
4. **Enable Feed Assist** -> Resume normal operation
5. **Update State** -> Save new slot index
6. **Continue Printing** -> Seamless continuation

### Enable/Disable
```gcode
# Enable endless spool
ACE_ENABLE_ENDLESS_SPOOL

# Disable endless spool
ACE_DISABLE_ENDLESS_SPOOL

# Check status
ACE_ENDLESS_SPOOL_STATUS
```

### Behavior
- **Enabled**: Automatic switching on runout
- **Disabled**: Print pauses on runout (standard behavior)
- **No Available Slots**: Print pauses automatically

## Inventory Management

Track filament materials, colors, and printing temperatures for each slot.

### Set Slot Information
```gcode
# Set slot with filament
ACE_SET_SLOT INDEX=0 COLOR=255,0,0 MATERIAL=PLA TEMP=210

# Set slot as empty
ACE_SET_SLOT INDEX=1 EMPTY=1
```

### Query Inventory
```gcode
# Get all slots as JSON
ACE_QUERY_SLOTS
```

### Persistent Storage
- Inventory is automatically saved to Klipper's `save_variables`
- Restored on restart
- Manual save: `ACE_SAVE_INVENTORY`

## Wiring

See [WIRING.md](WIRING.md) and the images under `img/` for the full ACE 2
Pro connection reference. Summary:

- ACE 2 Pro signal port: 6-pin Micro-Fit 3.0 2x3P. Only 3 contacts are
  wired: GND, D+, D- (used as RS485 A and B through the adapter).
- Never connect the 5V contact or the two NC contacts.
- Adapter GND -> GND, A/485+/D+ -> one data contact, B/485-/D- -> the
  other. Swap A/B if the unit does not answer.
- The driver auto-detects the adapter at /dev/serial/by-id (usb-1a86_*).

## Credits

This project is based on excellent work from:

- **ACEResearch** (printers-for-people/ACEResearch) - Original ACE Pro research
- **DuckACE** (utkabobr/DuckACE) - Base driver implementation
- **BunyAce** (BlackFrogKok/BunnyACE) - Base driver fork
- **hakimio** (hakimio/U1-Ace, ace2 branch) - ACE 2 Pro protobuf protocol
  implementation and firmware analysis, which this project's ACE 2 Pro
  transport is ported from
- **Tareku99 / DnG-Crafts / decay71** - U1/ACE integration and wiring
  validation

## License

This project is licensed under the same terms as the original projects
it's based on.

---

**Note**: This is a work-in-progress driver. Please test thoroughly and
report any issues you encounter.
