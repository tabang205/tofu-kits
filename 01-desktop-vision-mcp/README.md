# 01-desktop-vision-mcp

A Windows MCP server (`stdio`) that watches a target window with `mss` and OpenCV frame diffs, then sends DirectX hardware ScanCode clicks and keystrokes via `PyDirectInput`.

Standard `pyautogui` calls use `SendInput` virtual keys, which DirectX games and elevated desktop apps often drop. Holding ScanCodes for 35ms (configurable via `hold_ms`) avoids that issue, and coordinates default to relative client-area pixels so DPI scaling stays consistent.

## Exposed tools

- `list_windows(filter_text)`: lists visible window handles (`hwnd`) and client screen bounds.
- `capture_window(title_substring, save_path)`: grabs a PNG snapshot of the matching window or current foreground window.
- `start_monitor` / `stop_monitor` / `get_monitor_status`: runs a background OpenCV diff loop and keeps the last 50 change events in memory.
- `wait_for_change(timeout_s, min_change_pct, title_substring)`: blocks until screen diff exceeds `min_change_pct` and writes a snapshot.
- `press_key` / `click_at`: sends ScanCode input relative to the target window after restoring focus if minimized.

## Setup

```bash
pip install -r requirements.txt
```

Set `TOFU_VISION_SNAPSHOT_DIR` if you want snapshots written outside `./snapshots`, then copy `mcp_config.example.json` into your MCP client configuration with absolute paths.
