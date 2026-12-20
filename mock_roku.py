"""A fake Roku TV that speaks the real ECP API, for testing this app offline.

Nothing here talks to your real TV - it listens on 127.0.0.1 only.
Run it on its own to try the remote against it:

  python tests/mock_roku.py            # prints the address, Ctrl+C to stop
  python roku_remote.py --ip 127.0.0.1 # (then set "port" in config.json to match)
"""

from __future__ import annotations

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

APPS = [
    ("12", "appl", "Netflix"),
    ("2285", "appl", "Hulu (+ Disney Bundle)"),
    ("31440", "appl", "Paramount+ with Showtime"),
    ("74519", "appl", "Pluto TV"),
    ("291097", "appl", "Disney Plus"),
    ("837", "appl", "YouTube"),
    ("tvinput.hdmi1", "tvin", "Xbox One"),
    ("tvinput.dtv", "tvin", "Live\u2022TV"),
]

# 1x1 transparent PNG - stands in for every channel icon.
ICON_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)

KNOWN_KEYS = {
    "Home", "Rev", "Fwd", "Play", "Select", "Left", "Right", "Down", "Up", "Back",
    "InstantReplay", "Info", "Backspace", "Search", "Enter", "FindRemote",
    "VolumeDown", "VolumeMute", "VolumeUp", "PowerOff", "PowerOn", "Power",
    "ChannelUp", "ChannelDown", "InputTuner", "InputHDMI1", "InputHDMI2",
    "InputHDMI3", "InputHDMI4", "InputAV1",
}  # fmt: skip


class MockRokuHandler(BaseHTTPRequestHandler):
    """Answers the ECP endpoints roku_client.py uses and records every request."""

    def log_message(self, fmt: str, *args: object) -> None:
        """Keep the console quiet."""

    def _reply(self, body: bytes = b"", status: int = 200, ctype: str = 'text/xml; charset="utf-8"') -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def _xml(self, text: str) -> None:
        self._reply(('<?xml version="1.0" encoding="UTF-8" ?>\n' + text).encode("utf-8"))

    def _handle(self) -> None:
        tv: MockRoku = self.server.tv  # type: ignore[attr-defined]
        parsed = urlparse(self.path)
        path = parsed.path
        tv.requests.append((self.command, self.path))
        post = self.command == "POST"

        if path == "/query/device-info" and not post:
            self._xml(tv.device_info_xml())
        elif path == "/query/apps" and not post:
            rows = "".join(
                f'  <app id="{i}" type="{t}" version="1.0.0">{n}</app>\n' for i, t, n in APPS
            )
            self._xml(f"<apps>\n{rows}</apps>\n")
        elif path == "/query/active-app" and not post:
            if tv.active_id:
                name = next((n for i, _t, n in APPS if i == tv.active_id), "?")
                self._xml(f'<active-app>\n  <app id="{tv.active_id}" type="appl" version="1.0.0">{name}</app>\n</active-app>\n')
            else:
                self._xml(
                    '<active-app>\n  <app id="562859" type="home" version="26.40.12" '
                    'ui-location="home">Roku Dynamic Menu</app>\n</active-app>\n'
                )
        elif path == "/query/media-player" and not post:
            if tv.active_id == "12":
                self._xml(
                    '<player error="false" state="play">\n'
                    '  <plugin bandwidth="14000000 bps" id="12" name="Netflix"/>\n'
                    "  <position>754000 ms</position>\n  <duration>3600000 ms</duration>\n"
                    "  <is_live>false</is_live>\n</player>\n"
                )
            else:
                self._xml('<player error="false" state="close"/>\n')
        elif path.startswith("/query/icon/") and not post:
            app_id = path.rsplit("/", 1)[-1]
            if any(i == app_id for i, _t, _n in APPS):
                self._reply(ICON_PNG, ctype="image/png")
            else:
                self._reply(status=404)
        elif post and path.split("/")[1] in ("keypress", "keydown", "keyup"):
            kind, key = path.split("/")[1], unquote(path.split("/", 2)[2])
            if tv.limited:
                self._reply(status=403)
            elif key.startswith("Lit_") and len(key) > 4:
                if kind == "keypress":
                    tv.typed += key[4:]
                self._reply()
            elif key in KNOWN_KEYS:
                if kind == "keypress":
                    tv.keys.append(key)
                    if key == "Backspace":
                        tv.typed = tv.typed[:-1]
                    elif key == "PowerOff":
                        tv.power_mode = "DisplayOff"
                    elif key in ("PowerOn", "Power") and tv.power_mode != "PowerOn":
                        tv.power_mode = "PowerOn"
                    elif key == "Home":
                        tv.active_id = ""
                self._reply()
            else:
                self._reply(status=400)
        elif post and path.startswith("/launch/"):
            app_id = path.rsplit("/", 1)[-1]
            if any(i == app_id for i, _t, _n in APPS):
                tv.active_id = app_id
                self._reply()
            else:
                self._reply(status=404)
        elif post and path == "/search/browse":
            tv.searches.append(parse_qs(parsed.query).get("keyword", [""])[0])
            self._reply()
        else:
            self._reply(status=404)

    do_GET = _handle
    do_POST = _handle


class MockRoku:
    """Context manager: with MockRoku() as tv: ...  -> tv.port, tv.requests, tv.keys"""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.httpd = ThreadingHTTPServer((host, port), MockRokuHandler)
        self.httpd.daemon_threads = True
        self.httpd.tv = self  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.requests: list[tuple[str, str]] = []
        self.keys: list[str] = []
        self.searches: list[str] = []
        self.typed = ""
        self.active_id = "12"
        self.power_mode = "PowerOn"
        self.limited = False  # True = "Control by mobile apps" is set to Limited
        self.user_name = "Living Room TV"  # "" = never renamed, like a TV out of the box

    @property
    def port(self) -> int:
        return int(self.httpd.server_address[1])

    def paths(self) -> list[str]:
        return [path for _method, path in self.requests]

    def clear(self) -> None:
        self.requests.clear()
        self.keys.clear()
        self.searches.clear()
        self.typed = ""

    def device_info_xml(self) -> str:
        return f"""<device-info>
  <serial-number>MOCK00000001</serial-number>
  <vendor-name>Insignia</vendor-name>
  <model-name>Mock Roku TV</model-name>
  <model-number>7000X</model-number>
  <friendly-device-name>INSIGNIA\u2022Roku TV - MOCK00000001</friendly-device-name>
  <friendly-model-name>INSIGNIA\u2022Roku TV</friendly-model-name>
  <user-device-name>{self.user_name}</user-device-name>
  <wifi-mac>aa:bb:cc:dd:ee:01</wifi-mac>
  <ethernet-mac>aa:bb:cc:dd:ee:02</ethernet-mac>
  <network-type>wifi</network-type>
  <software-version>14.5.0</software-version>
  <is-tv>true</is-tv>
  <power-mode>{self.power_mode}</power-mode>
  <supports-find-remote>false</supports-find-remote>
  <supports-ecp-setting-control>true</supports-ecp-setting-control>
  <ecp-setting-mode>{"limited" if self.limited else "default"}</ecp-setting-mode>
</device-info>
"""

    def start(self) -> "MockRoku":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def __enter__(self) -> "MockRoku":
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()


if __name__ == "__main__":
    tv = MockRoku(port=8060).start()
    print(f"Mock Roku listening on http://127.0.0.1:{tv.port}")
    print(f"Try:  curl http://127.0.0.1:{tv.port}/query/device-info")
    try:
        while True:
            threading.Event().wait(1)
    except KeyboardInterrupt:
        pass
    for method, path in tv.requests:
        print(f"  {method} {path}")
    tv.stop()

