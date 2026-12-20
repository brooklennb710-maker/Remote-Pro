"""Roku External Control Protocol (ECP) client.

Pure Python standard library - no pip installs needed.

Everything goes over plain HTTP to the TV on port 8060:

  GET  /query/device-info     model, name, power mode, MAC addresses
  GET  /query/apps            installed channels and TV inputs
  GET  /query/active-app      what is on screen right now
  GET  /query/media-player    playback state, position, duration
  GET  /query/icon/<id>       a channel's icon (PNG or JPEG)
  POST /keypress/<Key>        tap a remote key
  POST /keydown/<Key>         start holding a key
  POST /keyup/<Key>           release it
  POST /keypress/Lit_<char>   type one character into an on-screen keyboard
  POST /launch/<id>           open a channel or switch to a TV input
  POST /search/browse         open Roku Search with a keyword

Also here: finding Rokus on the network (SSDP, then a subnet scan as a
fallback) and Wake-on-LAN, which is the only thing that reaches a Roku TV in
deep standby.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ECP_PORT = 8060
SSDP_ADDR = "239.255.255.250"
SSDP_PORT = 1900

# Friendly name (lowercase, letters and digits only) -> ECP key name.
KEYS: dict[str, str] = {
    "home": "Home",
    "back": "Back",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "select": "Select",
    "ok": "Select",
    "play": "Play",
    "pause": "Play",
    "playpause": "Play",
    "rev": "Rev",
    "rewind": "Rev",
    "reverse": "Rev",
    "fwd": "Fwd",
    "forward": "Fwd",
    "fastforward": "Fwd",
    "replay": "InstantReplay",
    "instantreplay": "InstantReplay",
    "info": "Info",
    "options": "Info",
    "star": "Info",
    "backspace": "Backspace",
    "search": "Search",
    "enter": "Enter",
    "findremote": "FindRemote",
    # Roku TVs only
    "volumeup": "VolumeUp",
    "volup": "VolumeUp",
    "volumedown": "VolumeDown",
    "voldown": "VolumeDown",
    "volumemute": "VolumeMute",
    "mute": "VolumeMute",
    "power": "Power",
    "poweron": "PowerOn",
    "poweroff": "PowerOff",
    "channelup": "ChannelUp",
    "chup": "ChannelUp",
    "channeldown": "ChannelDown",
    "chdown": "ChannelDown",
    "inputtuner": "InputTuner",
    "tuner": "InputTuner",
    "antenna": "InputTuner",
    "inputhdmi1": "InputHDMI1",
    "hdmi1": "InputHDMI1",
    "inputhdmi2": "InputHDMI2",
    "hdmi2": "InputHDMI2",
    "inputhdmi3": "InputHDMI3",
    "hdmi3": "InputHDMI3",
    "inputhdmi4": "InputHDMI4",
    "hdmi4": "InputHDMI4",
    "inputav1": "InputAV1",
    "av": "InputAV1",
    "av1": "InputAV1",
}

ECP_HINT = (
    "On the TV open Settings > System > Advanced system settings > "
    "Control by mobile apps > Network access and choose Enabled (Default on older TVs)."
)


class RokuError(RuntimeError):
    """Something went wrong talking to the Roku."""


class RokuUnreachable(RokuError):
    """Nothing answered - wrong IP, the TV is in standby, or network control is off."""


class RokuForbidden(RokuError):
    """The TV answered but refused (HTTP 403) - network control is limited or off."""


def resolve_key(name: str) -> str:
    """Map a friendly key name ("vol up", "OK", "hdmi1") onto its ECP key name."""
    key = re.sub(r"[^a-z0-9]+", "", (name or "").lower())
    if key in KEYS:
        return KEYS[key]
    for ecp_name in set(KEYS.values()):  # exact ECP names work too
        if ecp_name.lower() == key:
            return ecp_name
    raise RokuError(f"Unknown key {name!r}. Known keys: {', '.join(sorted(KEYS))}")


def literal_key(char: str) -> str:
    """ECP key that types one character: "a" -> "Lit_a", " " -> "Lit_%20"."""
    return "Lit_" + urllib.parse.quote(char, safe="")


def normalize_mac(mac: str) -> str:
    """"1C-1E-E3-BF-AF-34" -> "1c:1e:e3:bf:af:34". Returns "" if it is not a MAC."""
    digits = re.sub(r"[^0-9a-fA-F]", "", mac or "").lower()
    if len(digits) != 12 or digits == "0" * 12:
        return ""
    return ":".join(digits[i : i + 2] for i in range(0, 12, 2))


def clean_name(text: str | None) -> str:
    """Tidy a name from the TV: Roku puts bullets and odd spaces in some of them."""
    return re.sub(r"[\s\u2022\u00b7\u00a0]+", " ", text or "").strip()


def _millis(text: str | None) -> int | None:
    """"12345 ms" -> 12345."""
    match = re.match(r"\s*(\d+)", text or "")
    return int(match.group(1)) if match else None


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Roku:
    """HTTP client for one Roku TV or Roku player."""

    def __init__(self, host: str, port: int = ECP_PORT, timeout: float = 4.0) -> None:
        if not host:
            raise RokuError("No Roku address is set. Use Find TV, or type the TV's IP.")
        self.host = host
        self.port = int(port or ECP_PORT)
        self.timeout = timeout

    # ---------------------------------------------------------------- plumbing
    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[bytes, str]:
        url = f"http://{self.host}:{self.port}/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        req = urllib.request.Request(url, data=b"" if method == "POST" else None, method=method)
        req.add_header("User-Agent", "roku-remote/2.0")
        try:
            with _NO_PROXY.open(req, timeout=timeout or self.timeout) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise RokuForbidden(f"The TV refused that command (HTTP {exc.code}). {ECP_HINT}") from exc
            raise RokuError(f"The TV answered HTTP {exc.code} for /{path.lstrip('/')}") from exc
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise RokuUnreachable(
                f"No answer from the TV at {self.host}:{self.port} ({reason}). "
                "It is probably in standby, or its address changed."
            ) from exc

    def _xml(self, path: str, timeout: float | None = None) -> ET.Element:
        body, _ctype = self._request("GET", path, timeout=timeout)
        try:
            return ET.fromstring(body)
        except ET.ParseError as exc:
            raise RokuError(f"Could not read the TV's answer for /{path}: {exc}") from exc

    # -------------------------------------------------------------------- keys
    def keypress(self, key: str) -> None:
        self._request("POST", f"keypress/{key}")

    def keydown(self, key: str) -> None:
        self._request("POST", f"keydown/{key}")

    def keyup(self, key: str) -> None:
        self._request("POST", f"keyup/{key}")

    def press(self, name: str, times: int = 1) -> None:
        """Tap a key by its friendly name, optionally several times."""
        key = resolve_key(name)
        for _ in range(max(1, int(times))):
            self.keypress(key)

    def hold(self, name: str, seconds: float = 1.0) -> None:
        """Hold a key down for a while, and always let go of it again."""
        key = resolve_key(name)
        self.keydown(key)
        try:
            time.sleep(max(0.05, min(10.0, seconds)))
        finally:
            self.keyup(key)

    def type_text(self, text: str) -> None:
        """Type into whatever on-screen keyboard is showing on the TV."""
        for char in text:
            if char == "\n":
                self.keypress("Enter")
            elif char >= " ":
                self.keypress(literal_key(char))

    # --------------------------------------------------------------- launching
    def launch(self, app_id: int | str, params: dict[str, str] | None = None) -> None:
        """Open a channel ("12") or switch to a TV input ("tvinput.hdmi1")."""
        app_id = str(app_id).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", app_id):
            raise RokuError(f"{app_id!r} is not a channel id.")
        self._request("POST", f"launch/{app_id}", params=params)

    def search(self, keyword: str) -> None:
        """Open Roku Search on the TV with this keyword already entered."""
        keyword = keyword.strip()
        if not keyword:
            raise RokuError("Nothing to search for.")
        self._request("POST", "search/browse", params={"keyword": keyword})

    # ----------------------------------------------------------------- queries
    def device_info(self, timeout: float | None = None) -> dict[str, str]:
        root = self._xml("query/device-info", timeout=timeout)
        return {child.tag: (child.text or "").strip() for child in root}

    def apps(self) -> list[dict[str, str]]:
        """Installed channels and TV inputs: [{"id", "name", "type"}], A to Z.

        type is "appl" for a channel and "tvin" for a TV input (HDMI, antenna).
        """
        root = self._xml("query/apps")
        found = []
        for node in root.iter("app"):
            app_id = node.get("id", "")
            if not app_id:
                continue
            name = clean_name(node.text) or f"Channel {app_id}"
            port = re.fullmatch(r"tvinput\.hdmi(\d)", app_id)
            if port and "hdmi" not in name.lower():  # "Xbox One" x3 -> say which socket
                name += f" (HDMI {port.group(1)})"
            found.append({"id": app_id, "name": name, "type": node.get("type", "appl")})
        found.sort(key=lambda a: a["name"].lower())
        return found

    def active_app(self) -> dict[str, str]:
        """{"id", "name", "type"} for whatever is on screen. The home screen has id ""."""
        root = self._xml("query/active-app")
        out = {"id": "", "name": "", "type": ""}
        app = root.find("app")
        if app is not None:
            out = {
                "id": app.get("id", ""),
                "name": clean_name(app.text),
                "type": app.get("type", ""),
            }
            if out["type"] == "home" or not out["id"]:  # newer TVs report home as an app
                out = {"id": "", "name": "Home", "type": "home"}
        saver = root.find("screensaver")
        if saver is not None:
            out["screensaver"] = (saver.text or "").strip() or "Screensaver"
        return out

    def media_player(self) -> dict[str, object]:
        """{"state", "position", "duration", "live"} - times in milliseconds or None."""
        root = self._xml("query/media-player")
        return {
            "state": root.get("state", ""),
            "position": _millis(root.findtext("position")),
            "duration": _millis(root.findtext("duration")),
            "live": (root.findtext("is_live") or "").strip().lower() == "true",
        }

    def icon(self, app_id: str) -> tuple[bytes, str]:
        """A channel's icon as (image bytes, content type)."""
        app_id = str(app_id).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", app_id):
            raise RokuError(f"{app_id!r} is not a channel id.")
        body, ctype = self._request("GET", f"query/icon/{app_id}")
        if not body:
            raise RokuError(f"The TV has no icon for {app_id}.")
        return body, (ctype.split(";")[0].strip() or "image/png")

    def is_reachable(self, timeout: float = 1.5) -> bool:
        try:
            self.device_info(timeout=timeout)
            return True
        except RokuError:
            return False


# ------------------------------------------------------------- name matching
def _norm(text: str) -> str:
    """Lowercase and drop punctuation: "Paramount+" -> "paramount"."""
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def find_app(wanted: str, apps: list[dict[str, str]]) -> dict[str, str] | None:
    """Best match for a name like "paramount" in a list of apps, or None."""
    target = _norm(wanted)
    if not target:
        return None
    for app in apps:  # exact
        if _norm(app["name"]) == target:
            return app
    starts = [a for a in apps if _norm(a["name"]).startswith(target)]
    if starts:  # "hulu" -> "Hulu (+ Disney Bundle)"; shortest name is the closest
        return min(starts, key=lambda a: len(a["name"]))
    contains = [a for a in apps if target in _norm(a["name"]) or _norm(a["name"]) in target]
    if contains:
        return min(contains, key=lambda a: len(a["name"]))
    words = [w for w in re.split(r"[^a-z0-9]+", wanted.lower()) if w]
    for app in apps:  # every word appears somewhere in the name
        name = _norm(app["name"])
        if words and all(w in name for w in words):
            return app
    return None


# ------------------------------------------------------------------- network
def local_ipv4_addresses() -> list[str]:
    """This PC's IPv4 addresses, the one the default route uses first."""
    found: list[str] = []
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))  # UDP "connect" sends nothing; it only picks a route
        found.append(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(str(info[4][0]))
    except OSError:
        pass
    unique: list[str] = []
    for addr in found:
        if addr not in unique and not addr.startswith(("127.", "169.254.", "0.")):
            unique.append(addr)
    return unique


def lan_addresses() -> list[str]:
    """Local addresses on a home-style private network (not VPN or carrier ranges)."""
    home = [
        ipaddress.ip_network("192.168.0.0/16"),
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("172.16.0.0/12"),
    ]
    return [a for a in local_ipv4_addresses() if any(ipaddress.ip_address(a) in net for net in home)]


def wake_on_lan(mac: str) -> int:
    """Broadcast a Wake-on-LAN magic packet on every local network.

    Returns how many packets went out (0 means the MAC was unusable).
    """
    mac = normalize_mac(mac)
    if not mac:
        return 0
    packet = b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16
    sent = 0
    for local in local_ipv4_addresses() or [""]:
        targets = ["255.255.255.255"]
        if local:
            targets.append(local.rsplit(".", 1)[0] + ".255")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            if local:
                sock.bind((local, 0))
            for target in targets:
                for port in (9, 7):
                    try:
                        sock.sendto(packet, (target, port))
                        sent += 1
                    except OSError:
                        pass
        except OSError:
            pass
        finally:
            sock.close()
    return sent


def ssdp_discover(timeout: float = 2.5) -> list[dict[str, object]]:
    """Ask the network "any Rokus here?" - returns [{"ip", "port"}]."""
    probe = (
        "M-SEARCH * HTTP/1.1\r\n"
        f"HOST: {SSDP_ADDR}:{SSDP_PORT}\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 2\r\n"
        "ST: roku:ecp\r\n"
        "\r\n"
    ).encode("ascii")

    socks: list[socket.socket] = []
    for local in local_ipv4_addresses() or [""]:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if local:
                sock.bind((local, 0))
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.setblocking(False)
            sock.sendto(probe, (SSDP_ADDR, SSDP_PORT))
            sock.sendto(probe, (SSDP_ADDR, SSDP_PORT))  # UDP is lossy; ask twice
            socks.append(sock)
        except OSError:
            sock.close()

    found: dict[str, dict[str, object]] = {}
    deadline = time.monotonic() + timeout
    try:
        while socks and time.monotonic() < deadline:
            got_any = False
            for sock in socks:
                try:
                    data, addr = sock.recvfrom(4096)
                except OSError:
                    continue
                got_any = True
                text = data.decode("utf-8", "replace")
                if "roku" not in text.lower():
                    continue
                match = re.search(r"(?im)^location:\s*https?://([^:/\s]+):(\d+)", text)
                ip = match.group(1) if match else addr[0]
                found.setdefault(ip, {"ip": ip, "port": int(match.group(2)) if match else ECP_PORT})
            if not got_any:
                time.sleep(0.05)
    finally:
        for sock in socks:
            sock.close()
    return list(found.values())


def scan_subnets(port: int = ECP_PORT, timeout: float = 0.4) -> list[dict[str, object]]:
    """Try every address on the local /24 networks for an open ECP port."""
    candidates: list[str] = []
    for local in lan_addresses():
        prefix = local.rsplit(".", 1)[0]
        for last in range(1, 255):
            addr = f"{prefix}.{last}"
            if addr != local and addr not in candidates:
                candidates.append(addr)

    def is_open(addr: str) -> str | None:
        try:
            with socket.create_connection((addr, port), timeout=timeout):
                return addr
        except OSError:
            return None

    if not candidates:
        return []
    with ThreadPoolExecutor(max_workers=128) as pool:
        return [{"ip": addr, "port": port} for addr in pool.map(is_open, candidates) if addr]


def describe(ip: str, port: int = ECP_PORT, timeout: float = 2.0) -> dict[str, object] | None:
    """Name, model and MAC of the Roku at this address, or None if it is not a Roku."""
    try:
        info = Roku(ip, port=port, timeout=timeout).device_info()
    except RokuError:
        return None
    if not info:
        return None
    return {
        "ip": ip,
        "port": port,
        "name": device_name(info),
        "model": info.get("model-name", ""),
        "serial": info.get("serial-number", ""),
        "mac": device_mac(info),
    }


def find_rokus(timeout: float = 2.5) -> list[dict[str, object]]:
    """Every Roku on the network, with names. SSDP first, then a subnet scan."""
    hits = ssdp_discover(timeout)
    if not hits:
        hits = scan_subnets()
    devices = []
    for hit in hits:
        device = describe(str(hit["ip"]), int(hit["port"]))  # type: ignore[call-overload]
        if device:
            devices.append(device)
    devices.sort(key=lambda d: str(d["name"]).lower())
    return devices


def device_name(info: dict[str, str]) -> str:
    """The name you gave the TV, or its factory name without the serial number."""
    if clean_name(info.get("user-device-name")):
        return clean_name(info["user-device-name"])
    name = clean_name(info.get("friendly-device-name") or info.get("default-device-name"))
    serial = info.get("serial-number", "")
    if serial and name.endswith(serial):
        name = name[: -len(serial)].rstrip(" -")
    return name or clean_name(info.get("friendly-model-name") or info.get("model-name")) or "Roku"


def device_mac(info: dict[str, str]) -> str:
    """The MAC of the interface the TV is actually using (that is the one to wake)."""
    wired = normalize_mac(info.get("ethernet-mac", ""))
    wifi = normalize_mac(info.get("wifi-mac", ""))
    if info.get("network-type", "").lower() == "ethernet":
        return wired or wifi
    return wifi or wired

