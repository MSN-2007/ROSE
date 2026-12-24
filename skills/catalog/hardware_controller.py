"""
skills/catalog/hardware_controller.py — Self-Improving Hardware & Embedded Controller Skill

Detects connected hardware (ESP32, ESP8266, Arduino, Raspberry Pi / Pico, USB-UART bridges),
identifies what each device is and what it does, generates starter firmware/scripts,
sends gated serial commands, and continuously improves its knowledge base as the user
adds custom board data, pinouts, sensor wiring, and recipes.

Security Tiers:
- Tier 0: scan, inspect, list_kb, generate_code (read-only)
- Tier 1: learn, feedback (reversible local knowledge base updates)
- Tier 2: command (serial/hardware write — requires SecurityBroker approval & honors dry_run)
"""

from __future__ import annotations

import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SKILL_META = {
    "name": "hardware_controller",
    "description": (
        "Detect and identify connected hardware (ESP32/ESP8266, Arduino, Raspberry Pi), "
        "explain what it does, generate starter code, send gated serial commands, and "
        "self-improve from user-supplied board/sensor knowledge."
    ),
    "version": "1.0.0",
    "author": "ROSE",
    "tags": ["hardware", "esp32", "arduino", "raspberry-pi", "iot", "serial", "self-improving"],
    "tier": 0,
}

BASE_DIR = Path(__file__).resolve().parent.parent.parent
KB_FILE = BASE_DIR / "memory" / "hardware_kb.json"

# ── Built-in USB VID:PID & keyword signatures for common boards ──────────────
USB_SIGNATURES: list[dict[str, Any]] = [
    {
        "vid": "303A",
        "pid": None,
        "board_id": "esp32_native",
        "name": "Espressif ESP32-S2 / S3 / C3 (Native USB)",
        "family": "ESP32",
    },
    {
        "vid": "10C4",
        "pid": "EA60",
        "board_id": "esp32",
        "name": "CP210x USB-to-UART Bridge (Commonly ESP32 / ESP8266 DevKit)",
        "family": "ESP32",
    },
    {
        "vid": "1A86",
        "pid": "7523",
        "board_id": "esp8266_or_arduino_ch340",
        "name": "CH340 USB-Serial Bridge (ESP8266 NodeMCU / ESP32 / Arduino Nano clone)",
        "family": "ESP/Arduino",
    },
    {
        "vid": "1A86",
        "pid": "55D4",
        "board_id": "esp32",
        "name": "CH9102 USB-Serial Bridge (ESP32 DevKit)",
        "family": "ESP32",
    },
    {
        "vid": "2341",
        "pid": "0043",
        "board_id": "arduino_uno",
        "name": "Arduino Uno (Rev3)",
        "family": "Arduino",
    },
    {
        "vid": "2341",
        "pid": "0042",
        "board_id": "arduino_mega",
        "name": "Arduino Mega 2560",
        "family": "Arduino",
    },
    {
        "vid": "2341",
        "pid": None,
        "board_id": "arduino_uno",
        "name": "Arduino Official Board",
        "family": "Arduino",
    },
    {
        "vid": "2E8A",
        "pid": None,
        "board_id": "raspberry_pi_pico",
        "name": "Raspberry Pi Pico / RP2040",
        "family": "Raspberry Pi",
    },
    {
        "vid": "0403",
        "pid": "6001",
        "board_id": "ftdi_uart",
        "name": "FTDI FT232R USB-UART Adapter (Arduino Pro Mini / ESP / Serial Debug)",
        "family": "UART Bridge",
    },
]

# ── Seed Hardware Knowledge Base (user can expand & self-improve) ────────────
DEFAULT_KB: dict[str, Any] = {
    "version": 1,
    "boards": {
        "esp32": {
            "name": "ESP32 (Espressif)",
            "family": "ESP",
            "mcu": "Dual-core Xtensa LX6 up to 240 MHz (or RISC-V on C3/C6)",
            "logic_voltage": "3.3V (NOT 5V tolerant on GPIO!)",
            "power_input": "5V via USB or VIN, 3.3V regulated",
            "connectivity": ["Wi-Fi 802.11 b/g/n", "Bluetooth / BLE"],
            "gpio_count": 34,
            "default_baud": 115200,
            "what_it_does": (
                "Wi-Fi + Bluetooth microcontroller ideal for IoT sensors, smart-home nodes, "
                "wireless telemetry, web servers, and edge automation."
            ),
            "tools": ["esptool.py", "PlatformIO", "Arduino IDE", "MicroPython"],
            "common_pins": {
                "builtin_led": "GPIO 2 (most DevKit v1 boards)",
                "i2c_default": "SDA=GPIO 21, SCL=GPIO 22",
                "spi_default": "MOSI=23, MISO=19, SCK=18, CS=5",
                "uart0": "TX=GPIO 1, RX=GPIO 3",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
        "esp8266": {
            "name": "ESP8266 (NodeMCU / Wemos D1 Mini)",
            "family": "ESP",
            "mcu": "Single-core Tensilica L106 80/160 MHz",
            "logic_voltage": "3.3V",
            "power_input": "5V via Micro-USB",
            "connectivity": ["Wi-Fi 802.11 b/g/n"],
            "gpio_count": 11,
            "default_baud": 115200,
            "what_it_does": (
                "Low-cost Wi-Fi microcontroller for simple IoT relays, temperature sensors, "
                "MQTT clients, and lightweight smart switches."
            ),
            "tools": ["esptool.py", "Arduino IDE", "MicroPython"],
            "common_pins": {
                "builtin_led": "GPIO 2 (active LOW)",
                "i2c_default": "SDA=GPIO 4 (D2), SCL=GPIO 5 (D1)",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
        "arduino_uno": {
            "name": "Arduino Uno (ATmega328P)",
            "family": "Arduino",
            "mcu": "8-bit AVR ATmega328P @ 16 MHz",
            "logic_voltage": "5V",
            "power_input": "5V USB or 7–12V DC barrel jack",
            "connectivity": ["USB-Serial (UART)", "I2C", "SPI"],
            "gpio_count": 14,
            "default_baud": 9600,
            "what_it_does": (
                "Beginner-friendly 5V microcontroller for motor control, servos, relays, "
                "analog sensors, robotics prototyping, and deterministic real-time I/O."
            ),
            "tools": ["arduino-cli", "Arduino IDE", "PlatformIO"],
            "common_pins": {
                "builtin_led": "D13",
                "i2c_default": "SDA=A4, SCL=A5",
                "pwm_pins": "D3, D5, D6, D9, D10, D11",
                "analog_in": "A0–A5 (10-bit ADC)",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
        "arduino_mega": {
            "name": "Arduino Mega 2560",
            "family": "Arduino",
            "mcu": "8-bit AVR ATmega2560 @ 16 MHz",
            "logic_voltage": "5V",
            "power_input": "5V USB or 7–12V DC jack",
            "connectivity": ["4x Hardware UART", "I2C", "SPI"],
            "gpio_count": 54,
            "default_baud": 9600,
            "what_it_does": (
                "High-pin-count 5V microcontroller for 3D printers, CNC controllers, "
                "multi-sensor robotics, and complex hardware rigs."
            ),
            "tools": ["arduino-cli", "Arduino IDE", "PlatformIO"],
            "common_pins": {
                "builtin_led": "D13",
                "i2c_default": "SDA=20, SCL=21",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
        "raspberry_pi": {
            "name": "Raspberry Pi (Single-Board Computer)",
            "family": "Raspberry Pi",
            "mcu": "ARM Cortex-A64 (Quad-core Linux SBC)",
            "logic_voltage": "3.3V GPIO (NOT 5V tolerant!)",
            "power_input": "5V USB-C (3A–5A depending on model)",
            "connectivity": ["Wi-Fi", "Bluetooth", "Ethernet", "HDMI", "CSI/DSI", "40-pin GPIO"],
            "gpio_count": 28,
            "default_baud": 115200,
            "what_it_does": (
                "Full Linux single-board computer capable of running Python, ROSE edge nodes, "
                "cameras, local servers, MQTT brokers, and direct GPIO/I2C/SPI hardware control."
            ),
            "tools": ["gpiozero", "RPi.GPIO", "lgpio", "raspi-config", "ssh"],
            "common_pins": {
                "i2c_default": "SDA=GPIO 2 (Pin 3), SCL=GPIO 3 (Pin 5)",
                "spi_default": "MOSI=GPIO 10, MISO=GPIO 9, SCLK=GPIO 11",
                "uart0": "TX=GPIO 14 (Pin 8), RX=GPIO 15 (Pin 10)",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
        "raspberry_pi_pico": {
            "name": "Raspberry Pi Pico / Pico W (RP2040)",
            "family": "Raspberry Pi",
            "mcu": "Dual-core ARM Cortex-M0+ @ 133 MHz",
            "logic_voltage": "3.3V",
            "power_input": "5V Micro-USB (VBUS) or 1.8–5.5V VSYS",
            "connectivity": ["USB", "PIO State Machines", "Wi-Fi/BLE on Pico W"],
            "gpio_count": 26,
            "default_baud": 115200,
            "what_it_does": (
                "Fast 3.3V microcontroller with programmable I/O (PIO) ideal for MicroPython, "
                "precision timing, USB HID devices, and compact embedded controllers."
            ),
            "tools": ["MicroPython", "Thonny", "mpremote", "Pico SDK"],
            "common_pins": {
                "builtin_led": "GP25 (Pico) / 'LED' (Pico W)",
                "i2c0": "SDA=GP4, SCL=GP5",
            },
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
        },
    },
    "custom_entries": [],
    "feedback_log": [],
}


def _load_kb() -> dict[str, Any]:
    KB_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not KB_FILE.exists():
        KB_FILE.write_text(json.dumps(DEFAULT_KB, indent=2, ensure_ascii=False), encoding="utf-8")
        return json.loads(json.dumps(DEFAULT_KB))
    try:
        data = json.loads(KB_FILE.read_text(encoding="utf-8"))
        if "boards" not in data:
            data["boards"] = DEFAULT_KB["boards"]
        return data
    except Exception:
        return json.loads(json.dumps(DEFAULT_KB))


def _save_kb(kb: dict[str, Any]) -> None:
    KB_FILE.parent.mkdir(parents=True, exist_ok=True)
    KB_FILE.write_text(json.dumps(kb, indent=2, ensure_ascii=False), encoding="utf-8")


def _match_usb_signature(vid: str | None, pid: str | None, description: str) -> dict[str, Any] | None:
    vid_u = (vid or "").upper().replace("0X", "")
    pid_u = (pid or "").upper().replace("0X", "")
    desc_l = (description or "").lower()

    for sig in USB_SIGNATURES:
        if sig["vid"] == vid_u and (sig["pid"] is None or sig["pid"] == pid_u):
            return sig

    # Keyword fallback from OS device description
    if "esp32" in desc_l or "cp210" in desc_l or "ch9102" in desc_l:
        return {"board_id": "esp32", "name": "ESP32 / USB-UART Device", "family": "ESP32"}
    if "esp8266" in desc_l or "nodemcu" in desc_l:
        return {"board_id": "esp8266", "name": "ESP8266 NodeMCU", "family": "ESP8266"}
    if "arduino" in desc_l:
        return {"board_id": "arduino_uno", "name": "Arduino Board", "family": "Arduino"}
    if "pico" in desc_l or "rp2040" in desc_l:
        return {"board_id": "raspberry_pi_pico", "name": "Raspberry Pi Pico", "family": "Raspberry Pi"}
    if "ch340" in desc_l:
        return {"board_id": "esp8266", "name": "CH340 Serial Device (ESP/Arduino)", "family": "ESP/Arduino"}
    return None


def scan_hardware() -> dict[str, Any]:
    """Scan local serial/USB ports and check if running on a Raspberry Pi host (Tier 0)."""
    devices: list[dict[str, Any]] = []
    os_name = platform.system()

    # Check if host itself is a Raspberry Pi
    is_rpi_host = False
    rpi_model = ""
    model_file = Path("/proc/device-tree/model")
    if model_file.exists():
        try:
            rpi_model = model_file.read_text(errors="ignore").strip("\x00\n ")
            if "raspberry pi" in rpi_model.lower():
                is_rpi_host = True
        except Exception:
            pass

    # 1. Try pyserial if installed
    used_pyserial = False
    try:
        import serial.tools.list_ports  # type: ignore

        used_pyserial = True
        for p in serial.tools.list_ports.comports():
            vid = f"{p.vid:04X}" if p.vid else None
            pid = f"{p.pid:04X}" if p.pid else None
            sig = _match_usb_signature(vid, pid, f"{p.description} {p.manufacturer or ''}")
            devices.append({
                "port": p.device,
                "description": p.description,
                "manufacturer": p.manufacturer or "Unknown",
                "vid": vid,
                "pid": pid,
                "identified_as": sig["name"] if sig else "Unidentified Serial/USB Device",
                "board_id": sig["board_id"] if sig else "unknown",
                "family": sig["family"] if sig else "Unknown",
            })
    except Exception:
        pass

    # 2. OS-native fallback if pyserial is unavailable
    if not used_pyserial:
        if os_name == "Windows":
            try:
                cmd = (
                    "Get-CimInstance Win32_PnPEntity | "
                    "Where-Object { $_.Name -match '\\(COM\\d+\\)' } | "
                    "Select-Object Name, DeviceID, Manufacturer | ConvertTo-Json -Compress"
                )
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-Command", cmd],
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                    text=True,
                ).strip()
                if out:
                    parsed = json.loads(out)
                    if isinstance(parsed, dict):
                        parsed = [parsed]
                    for item in parsed:
                        name = str(item.get("Name", ""))
                        dev_id = str(item.get("DeviceID", ""))
                        vid = pid = None
                        if "VID_" in dev_id.upper():
                            vid = dev_id.upper().split("VID_")[1][:4]
                        if "PID_" in dev_id.upper():
                            pid = dev_id.upper().split("PID_")[1][:4]
                        sig = _match_usb_signature(vid, pid, name)
                        devices.append({
                            "port": name,
                            "description": name,
                            "manufacturer": item.get("Manufacturer") or "Unknown",
                            "vid": vid,
                            "pid": pid,
                            "identified_as": sig["name"] if sig else "Unidentified Serial/USB Device",
                            "board_id": sig["board_id"] if sig else "unknown",
                            "family": sig["family"] if sig else "Unknown",
                        })
            except Exception:
                pass
        else:
            for pattern in ("ttyUSB*", "ttyACM*", "cu.usb*", "cu.SLAB*"):
                for dev in sorted(Path("/dev").glob(pattern)):
                    devices.append({
                        "port": str(dev),
                        "description": dev.name,
                        "manufacturer": "Unknown",
                        "vid": None,
                        "pid": None,
                        "identified_as": "Serial USB Device (install pyserial for VID/PID matching)",
                        "board_id": "unknown",
                        "family": "Serial",
                    })

    return {
        "os": os_name,
        "is_raspberry_pi_host": is_rpi_host,
        "raspberry_pi_model": rpi_model,
        "device_count": len(devices),
        "devices": devices,
    }


def inspect_board(board: str) -> dict[str, Any]:
    """Return detailed explanation of what a board is, its specs, pins, and learned notes (Tier 0)."""
    kb = _load_kb()
    key = board.strip().lower().replace(" ", "_").replace("-", "_")
    boards = kb.get("boards", {})

    # Direct or fuzzy match
    if key in boards:
        return {"found": True, "board_id": key, "profile": boards[key]}
    for b_id, profile in boards.items():
        if key in b_id or key in profile.get("name", "").lower():
            return {"found": True, "board_id": b_id, "profile": profile}

    return {
        "found": False,
        "board_id": key,
        "available_boards": list(boards.keys()),
        "hint": "Use action='learn' to teach ROSE about this hardware!",
    }


def learn_hardware(
    board_id: str,
    note: str = "",
    specs: dict[str, Any] | None = None,
    recipe: dict[str, str] | None = None,
) -> dict[str, Any]:
    """
    Self-improvement hook (Tier 1): Add new board specs, pinouts, troubleshooting notes,
    or working command/code recipes to memory/hardware_kb.json.
    """
    kb = _load_kb()
    key = board_id.strip().lower().replace(" ", "_").replace("-", "_")
    boards = kb.setdefault("boards", {})

    if key not in boards:
        boards[key] = {
            "name": (specs or {}).get("name", board_id),
            "family": (specs or {}).get("family", "Custom"),
            "mcu": (specs or {}).get("mcu", "User-defined"),
            "logic_voltage": (specs or {}).get("logic_voltage", "Check datasheet"),
            "what_it_does": (specs or {}).get("what_it_does", "User-added hardware device."),
            "common_pins": (specs or {}).get("common_pins", {}),
            "notes": [],
            "recipes": [],
            "confidence": 1.0,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
    elif specs:
        for k, v in specs.items():
            if k == "common_pins" and isinstance(v, dict):
                boards[key].setdefault("common_pins", {}).update(v)
            else:
                boards[key][k] = v

    if note:
        boards[key].setdefault("notes", []).append({
            "text": note,
            "added_at": datetime.now(timezone.utc).isoformat(),
        })
    if recipe:
        boards[key].setdefault("recipes", []).append({
            **recipe,
            "added_at": datetime.now(timezone.utc).isoformat(),
        })

    boards[key]["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_kb(kb)
    return {
        "ok": True,
        "board_id": key,
        "total_notes": len(boards[key].get("notes", [])),
        "total_recipes": len(boards[key].get("recipes", [])),
        "kb_path": str(KB_FILE),
    }


def record_feedback(board_id: str, outcome: str, details: str = "") -> dict[str, Any]:
    """Record execution feedback (success/failure) to self-improve board confidence and notes (Tier 1)."""
    kb = _load_kb()
    key = board_id.strip().lower().replace(" ", "_").replace("-", "_")
    entry = {
        "board_id": key,
        "outcome": outcome.lower(),
        "details": details,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    kb.setdefault("feedback_log", []).append(entry)
    if key in kb.get("boards", {}):
        cur = float(kb["boards"][key].get("confidence", 1.0))
        delta = 0.05 if outcome.lower() == "success" else -0.05
        kb["boards"][key]["confidence"] = round(max(0.1, min(2.0, cur + delta)), 2)
    _save_kb(kb)
    return {"ok": True, "recorded": entry}


def generate_starter_code(board: str, task: str = "blink") -> str:
    """Generate basic starter code for ESP32, Arduino, or Raspberry Pi (Tier 0)."""
    b = board.strip().lower()
    t = task.strip().lower()

    if "esp" in b:
        if "wifi" in t:
            return (
                "// ESP32/ESP8266 Wi-Fi Scanner Sketch\n"
                "#include <WiFi.h>\n"
                "void setup() {\n"
                "  Serial.begin(115200);\n"
                "  WiFi.mode(WIFI_STA);\n"
                "  int n = WiFi.scanNetworks();\n"
                "  Serial.printf(\"Found %d networks\\n\", n);\n"
                "  for (int i = 0; i < n; i++) Serial.println(WiFi.SSID(i));\n"
                "}\nvoid loop() {}\n"
            )
        return (
            "// ESP32 Built-in LED Blink + Serial Heartbeat\n"
            "const int LED_PIN = 2;\n"
            "void setup() {\n"
            "  pinMode(LED_PIN, OUTPUT);\n"
            "  Serial.begin(115200);\n"
            "  Serial.println(\"ESP32_READY\");\n"
            "}\n"
            "void loop() {\n"
            "  digitalWrite(LED_PIN, HIGH); delay(500);\n"
            "  digitalWrite(LED_PIN, LOW);  delay(500);\n"
            "}\n"
        )

    if "arduino" in b:
        return (
            "// Arduino Uno/Mega Basic Blink + Serial Echo\n"
            "void setup() {\n"
            "  pinMode(LED_BUILTIN, OUTPUT);\n"
            "  Serial.begin(9600);\n"
            "  Serial.println(\"ARDUINO_READY\");\n"
            "}\n"
            "void loop() {\n"
            "  if (Serial.available()) {\n"
            "    String cmd = Serial.readStringUntil('\\n');\n"
            "    Serial.println(\"ACK:\" + cmd);\n"
            "  }\n"
            "  digitalWrite(LED_BUILTIN, HIGH); delay(500);\n"
            "  digitalWrite(LED_BUILTIN, LOW);  delay(500);\n"
            "}\n"
        )

    # Raspberry Pi (Python gpiozero)
    return (
        "# Raspberry Pi Basic GPIO Blink (gpiozero)\n"
        "from gpiozero import LED\n"
        "from time import sleep\n\n"
        "led = LED(17)  # BCM GPIO 17 (Pin 11)\n"
        "while True:\n"
        "    led.on(); sleep(0.5)\n"
        "    led.off(); sleep(0.5)\n"
    )


def send_serial_command(
    port: str,
    command: str,
    baudrate: int = 115200,
    dry_run: bool = True,
) -> dict[str, Any]:
    """
    Send a serial command to a connected ESP/Arduino/Pico device (Tier 2).
    Honors dry_run=True by default and enforces SecurityBroker approval.
    """
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "tier": 2,
            "would_send": {"port": port, "baudrate": baudrate, "command": command},
            "message": f"[DRY RUN] Would send '{command}' to {port} at {baudrate} baud.",
        }

    # Security Broker enforcement (mandatory for Tier 2)
    from actions.security_broker import get_security_broker

    def _exec_serial() -> dict[str, Any]:
        try:
            import serial  # type: ignore

            with serial.Serial(port, baudrate, timeout=2) as ser:
                ser.write((command.rstrip("\n") + "\n").encode("utf-8"))
                reply = ser.readline().decode("utf-8", errors="ignore").strip()
            return {"ok": True, "port": port, "sent": command, "reply": reply}
        except ImportError:
            return {
                "ok": False,
                "error": "pyserial is not installed. Test in sandbox or install pyserial to send live serial commands.",
            }
        except Exception as e:
            return {"ok": False, "error": f"Serial communication failed: {e}"}

    broker = get_security_broker()
    return broker.request_execution(
        tool_name="hardware_command",
        description=f"Send serial command '{command}' to {port} at {baudrate} baud",
        parameters={"port": port, "baudrate": baudrate, "command": command},
        execute_fn=_exec_serial,
        dry_run=dry_run,
    )


def run(
    action: str = "scan",
    board: str = "",
    note: str = "",
    specs: dict[str, Any] | None = None,
    recipe: dict[str, str] | None = None,
    task: str = "blink",
    port: str = "",
    command: str = "",
    baudrate: int = 115200,
    dry_run: bool = True,
    outcome: str = "success",
) -> str:
    """
    Unified entrypoint for ROSE's SkillManager.

    Actions:
    - scan: Detect connected USB/serial hardware & identify boards.
    - inspect: Explain what a board (esp32, esp8266, arduino_uno, raspberry_pi, etc.) is & does.
    - learn: Add custom specs, pinouts, notes, or recipes to the self-improving KB.
    - feedback: Log success/failure outcome to refine board confidence.
    - list_kb: List all known & user-taught boards.
    - generate_code: Generate starter ESP32 / Arduino / Raspberry Pi code.
    - command: Send a serial command (Tier 2 gated, dry_run=True by default).
    """
    act = action.strip().lower()

    if act == "scan":
        res = scan_hardware()
        lines = [
            f"🔌 **Hardware Scan ({res['os']})**",
            f"• Raspberry Pi Host: `{'Yes — ' + res['raspberry_pi_model'] if res['is_raspberry_pi_host'] else 'No'}`",
            f"• Serial/USB Devices Found: `{res['device_count']}`",
        ]
        for d in res["devices"]:
            vid_pid = f"{d['vid']}:{d['pid']}" if d["vid"] else "N/A"
            lines.append(
                f"  - **{d['port']}** → `{d['identified_as']}` (Family: {d['family']}, VID:PID={vid_pid})"
            )
        if not res["devices"]:
            lines.append("  *(No USB/serial microcontrollers detected right now. Plug in an ESP32/Arduino/Pico and re-scan.)*")
        return "\n".join(lines)

    if act == "inspect":
        res = inspect_board(board or "esp32")
        if not res["found"]:
            return (
                f"❓ Board `{board}` not in Hardware KB yet.\n"
                f"Known boards: `{', '.join(res['available_boards'])}`\n"
                f"Tip: Call `learn` with `board='{board}'` and `note='...'` to teach ROSE!"
            )
        p = res["profile"]
        lines = [
            f"🛠️ **{p.get('name', board)}** (`{res['board_id']}`)",
            f"• **What it does:** {p.get('what_it_does', 'N/A')}",
            f"• **MCU:** {p.get('mcu', 'N/A')} | **Logic Voltage:** `{p.get('logic_voltage', 'N/A')}`",
            f"• **Connectivity:** {', '.join(p.get('connectivity', [])) or 'N/A'}",
            f"• **Key Pins:** `{json.dumps(p.get('common_pins', {}))}`",
            f"• **Learned Notes:** `{len(p.get('notes', []))}` | **Saved Recipes:** `{len(p.get('recipes', []))}` | **Confidence:** `{p.get('confidence', 1.0)}`",
        ]
        for n in p.get("notes", [])[-3:]:
            lines.append(f"  - Note: {n['text']}")
        return "\n".join(lines)

    if act == "learn":
        if not board:
            return "⚠️ Provide `board` (e.g. 'esp32', 'arduino_uno', 'raspberry_pi', or a custom sensor name)."
        res = learn_hardware(board_id=board, note=note, specs=specs, recipe=recipe)
        return (
            f"🧠 **Hardware KB Updated (`{res['board_id']}`)**\n"
            f"• Notes stored: `{res['total_notes']}` | Recipes stored: `{res['total_recipes']}`\n"
            f"• Saved to: `{res['kb_path']}`"
        )

    if act == "feedback":
        res = record_feedback(board_id=board or "unknown", outcome=outcome, details=note)
        return f"📈 Feedback recorded for `{board}`: `{outcome}` ({note or 'no extra details'})."

    if act == "list_kb":
        kb = _load_kb()
        boards = kb.get("boards", {})
        lines = [f"📚 **Hardware Knowledge Base ({len(boards)} boards)**"]
        for b_id, p in boards.items():
            lines.append(
                f"• `{b_id}` — {p.get('name')} (Notes: {len(p.get('notes', []))}, Recipes: {len(p.get('recipes', []))})"
            )
        return "\n".join(lines)

    if act == "generate_code":
        code = generate_starter_code(board or "esp32", task=task)
        return f"💻 **Starter Code ({board or 'esp32'} — {task})**\n```\n{code}```"

    if act == "command":
        if not port or not command:
            return "⚠️ Provide `port` (e.g. 'COM3' or '/dev/ttyUSB0') and `command`."
        res = send_serial_command(port=port, command=command, baudrate=baudrate, dry_run=dry_run)
        return json.dumps(res, indent=2)

    return f"❓ Unknown hardware action '{action}'. Use: scan, inspect, learn, feedback, list_kb, generate_code, command."
