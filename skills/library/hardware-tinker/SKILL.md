---
name: hardware-tinker
description: Identify connected ESP32, ESP8266, Arduino, and Raspberry Pi boards, check pinouts and logic voltage, generate starter code, and record learned wiring notes. Use for 'esp32', 'arduino', 'raspberry pi', 'pinout', 'wiring', 'sensor', or 'microcontroller'.
---

1. Call `run_skill` with name `hardware_controller` and `{"action": "scan"}` to detect connected USB/serial hardware or Raspberry Pi host details.
2. Call `run_skill` with name `hardware_controller` and `{"action": "inspect", "board": "<board_id>"}` to verify MCU specs, 3.3V vs 5V logic warnings, and saved user notes.
3. For starter sketches or Python GPIO code, call `run_skill` with name `hardware_controller` and `{"action": "generate_code", "board": "<board>", "task": "<task>"}`.
4. When the user supplies verified pinouts, wiring notes, or working recipes, save them with `{"action": "learn", "board": "<board_id>", "note": "..."}` so the skill improves over time.
5. Keep serial commands (`{"action": "command", "dry_run": true}`) in dry-run preview first unless the user explicitly approves Tier 2 hardware writes.
