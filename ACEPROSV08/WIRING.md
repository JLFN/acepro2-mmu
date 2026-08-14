# ACE 2 Pro Wiring Reference

How to physically connect the Anycubic ACE 2 Pro to a host (this
machine's USB port or a printer host). The ACE Pro (1st gen) and the
ACE 2 Pro use different cables:

| Model | Required parts |
|---|---|
| ACE Pro | Micro-Fit 3.0 2x3P pigtail connector, USB 2.0 cable or USB-A breakout |
| ACE 2 Pro | Micro-Fit 3.0 2x3P pigtail connector, CH343 (preferred) or CH340/CH341 USB-to-RS485 adapter |

Do not use a direct USB cable for the ACE 2 Pro. It speaks RS485, not USB.

## Signal connector pinout

The ACE signal port is a 6-pin Micro-Fit 3.0 2x3P connector. Diagram
(img/ace2-signal-pinout.png) plus photos of the physical port and cable:

| Image | Shows |
|---|---|
| img/ace2-signal-pinout.png | Pinout diagram with the 6 contact labels |
| img/ace2-port.jpg | The physical signal port on the ACE |
| img/hakimio_Ace_to_A_Top.jpg / hakimio_Ace_to_A_bottom.jpg | The RS485 "A" contact wiring on the cable (top and bottom view) |
| img/hakimio_USB_A_Wiring.jpg | USB-A side wiring of the adapter cable |
| img/hakimio_ACE_CABLE.jpg | The complete adapter cable |

Front/mating side, clip/latch at the top:

```
             clip/latch
                ||
      +-------------------+
      | [NC]  [D+]  [D-]  |
      | [NC]  [GND] [5V]  |
      +-------------------+
```

WHICH CONTACTS TO USE: only 3 of the 6 contacts are wired for the ACE 2
Pro — GND (bottom middle), plus the two data contacts D+ and D- (used as
RS485 A and B). The 5V contact (bottom right) and the two NC contacts
(top left, bottom left) are never connected. 5V must never be connected:
it can damage the ACE, the adapter, the printer, or the host USB port.

## ACE 2 Pro connection (RS485)

```
Host USB port
    |
    |  USB
    |
 USB-to-RS485 adapter (CH343 preferred, CH340/CH341 community-tested)
    |
    |  RS485 A/B and GND
    |
 [splice/join A, B, and GND]
    |
    |  Micro-Fit 3.0 2x3P pigtail connector
    |
 ACE 2 Pro signal port
```

Wire the RS485 adapter to the Micro-Fit pigtail:

| Adapter label | ACE 2 Pro signal |
|---|---|
| GND | Ground |
| A, 485+, or adapter D+ | RS485 positive |
| B, 485-, or adapter D- | RS485 negative |
| VCC | Do not connect |

Notes:

- ACE 2 Pro should be on firmware 1.1.31 or newer.
- If the adapter enumerates but the ACE does not answer commands, swap
  the RS485 A and B wires.
- CH340/CH341 adapters enumerate as 1a86:7523 and may need this udev
  rule on the host (Linux):

```
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", MODE="0666", GROUP="dialout"
```

  Reload udev rules and reconnect the adapter after adding it.
- Verify the cable with a multimeter before connecting; cheap cables do
  not always follow the color standard.
- Expected serial paths on the host:

```
/dev/serial/by-id/usb-1a86_USB_Single_Serial_*   (ACE 2 Pro, CH343)
/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0 (community CH340)
/dev/ttyUSB0                                     (fallback)
```

## ACE Pro connection (USB, for reference)

Wire a USB cable to the same Micro-Fit pigtail:

| USB cable wire | ACE Pro signal connector |
|---|---|
| USB D- | D- |
| USB D+ | D+ |
| USB GND | GND |
| USB 5V | Do not connect |

## Source

Pinout and wiring tables verified from Tareku99's
SnapmakerU1-Extended-Firmware PR #531 documentation
(docs/anycubic_ace.md at commit a60e0fc), which cites community
validation from decay71/multiACE issue #46 for the CH340 USB-to-RS485
ACE 2 Pro path. Port photo from DnG-Crafts/U1-Ace (images/ACE_PORT.jpg).
