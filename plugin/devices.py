"""Find the capture card and the codecs by identity, never by /dev/video number.

V4L2 hands out the lowest free number. After a USB re-enumeration or a module
swap the card can become video0 and the decoder video2. Everything here only
reads sysfs, works without device access and never binds, unbinds or opens.
"""
from pathlib import Path

SYSFS = Path("/sys/class/video4linux")
CAMERA_ID = ("345f", "2109")
DECODER = "meson-video-decoder"
ENCODER = "meson-venc-h264"


class DeviceError(RuntimeError):
    """`code` is stable for programs, the message is for people."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Node:
    def __init__(self, path):
        self.sysfs = path
        self.number = int(path.name.removeprefix("video"))
        self.path = f"/dev/{path.name}"
        self.name = _text(path / "name")
        self.dev = _text(path / "dev")


class Camera(Node):
    """The capture node. `port` is the physical port, `devnum` changes on every plug-in."""

    def __init__(self, path, usb, others):
        super().__init__(path)
        self.port = usb.name
        self.devnum = int(_text(usb / "devnum"))
        self.paths = [self.path, *others]


def _text(path):
    return path.read_text().strip()


def _nodes(root):
    try:
        found = [p for p in root.iterdir() if p.name.startswith("video") and p.name[5:].isdigit()]
    except OSError:
        return []
    return sorted(found, key=lambda p: int(p.name[5:]))


def camera(root=None):
    """The one capture node of the one supported card, or DeviceError."""
    cards = {}
    for path in _nodes(root or SYSFS):
        try:
            interface = (path / "device").resolve(strict=True)
            if (interface / "driver").resolve(strict=True).name != "uvcvideo":
                continue
            usb = interface.parent
            if (_text(usb / "idVendor"), _text(usb / "idProduct")) != CAMERA_ID:
                continue
            index = int(_text(path / "index"))
        except (OSError, ValueError):
            continue  # The node vanished or is only half registered.
        cards.setdefault(usb, {})[index] = path
    if not cards:
        raise DeviceError("camera_missing", "supported capture card not found")
    if len(cards) != 1:
        raise DeviceError("camera_ambiguous", "more than one supported capture card")
    usb, nodes = cards.popitem()
    # uvcvideo registers the video stream as index 0. Index 1 is metadata.
    if 0 not in nodes:
        raise DeviceError("camera_missing", "capture node not registered")
    others = [f"/dev/{p.name}" for i, p in sorted(nodes.items()) if i]
    try:
        return Camera(nodes[0], usb, others)
    except (OSError, ValueError):
        raise DeviceError("camera_missing", "capture card disappeared") from None


def codec(name, root=None):
    found = []
    for path in _nodes(root or SYSFS):
        try:
            node = Node(path)
        except (OSError, ValueError):
            continue
        if node.name == name:
            found.append(node)
    if len(found) != 1:
        raise DeviceError("codec_missing" if not found else "codec_ambiguous",
                          f"expected one {name}, found {len(found)}")
    return found[0]


class CameraWatch:
    """Count losses and re-enumerations of the card from periodic sysfs polls."""

    def __init__(self, root=None):
        self.root = root
        self.card = None
        self.code = None
        self.losses = 0
        self.returns = 0
        self.changed_at = None
        self.lost_at = None

    def poll(self, now):
        try:
            card, code = camera(self.root), None
        except DeviceError as exc:
            card, code = None, exc.code
        old, first = self.card, self.changed_at is None
        same = (card and old and (card.port, card.devnum, card.path) == (old.port, old.devnum, old.path)
                or not card and not old and code == self.code)
        self.card, self.code = card, code
        if same and not first:
            return False
        self.changed_at = now
        if old:
            # A fast re-plug between two polls is also a loss.
            self.losses += 1
            self.lost_at = now
        if card and self.lost_at is not None:
            self.returns += 1
        return True

    def lost_since(self, moment):
        return self.lost_at is not None and self.lost_at >= moment

    def status(self, now):
        card = self.card
        return {"present": card is not None, "problem": self.code,
                "node": card.path if card else None, "port": card.port if card else None,
                "losses": self.losses, "returns": self.returns,
                "stable_s": None if self.changed_at is None else round(now - self.changed_at, 1)}
