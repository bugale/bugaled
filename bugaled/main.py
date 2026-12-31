import time
import tempfile
import logging
import sys
import contextlib
import json
import pathlib
import subprocess
import threading
from typing import Iterator

import hid
import psutil
from openrgb import OpenRGBClient
from openrgb.utils import RGBColor


CYCLE_TIME = 2.85
FPS = 60
CLOCKWISE = True

OPENRGB_PATH = r'C:\work\OpenRGB\OpenRGB.exe'
OPENRGB_CONFIG = pathlib.Path(tempfile.gettempdir()) / 'bugaled'
OPENRGB_IGNORED_DEVICES = ['ASUS ROG ASTRAL LC GeForce RTX 5090 OC', 'Corsair 1000D Obsidian', 'Corsair Lighting Node Core']
OPENRGB_SETTINGS = {
    'Detectors': {
        'hid_safe_mode': True,  # Otherwise the device numbers change when a USB device is unplugged
        'detectors': {name: False for name in OPENRGB_IGNORED_DEVICES}
    },
    'Server': {'legacy_workaround': True}  # Needed for openrgb-python
}
CORSAIR_VID = 0x1B1C
OBSIDIAN_PID = 0x1D00
LIGHTING_NODE_PID = 0x0C1A
QLFAN_PARTS = [4, 6, 12, 12]
OBSIDIAN_LEDS = 22
RING_LEDS = 24
HUES = [RGBColor.fromHSV(hue, 100, 100) for hue in range(360)]


class Devices:
    def __init__(self, client: OpenRGBClient) -> None:
        self.client = client

        # Hardware-controlled devices
        self.mobo = client.get_devices_by_name('ASUS ROG MAXIMUS Z690 EXTREME')[0]
        self.mobo.set_mode('rainbow')

        # Software-controlled devices
        self.cpu = client.get_devices_by_name('Corsair Commander Core')[0]
        self.cpu.set_mode('direct')
        for zone in self.cpu.zones[1:-1]:
            zone.resize(sum(QLFAN_PARTS))
        self.cpu.zones[-1].resize(sum(QLFAN_PARTS) + RING_LEDS - len(self.cpu.zones[0].colors))  # Adjust for unchangable incorrect ring LED count
        assert len(self.cpu.colors) == RING_LEDS + sum(QLFAN_PARTS) * 6
        [self.case] = hid.enumerate(CORSAIR_VID, OBSIDIAN_PID)
        self.nodes = hid.enumerate(CORSAIR_VID, LIGHTING_NODE_PID)
        assert len(self.nodes) >= 2


@contextlib.contextmanager
def get_devices() -> Iterator[Devices]:
    try:
        for proc_ in psutil.process_iter():
            try:
                if proc_.exe().lower() == OPENRGB_PATH.lower():
                    proc_.kill()
            except Exception:
                logging.exception('Failed to kill OpenRGB')
    except Exception:
        logging.exception('Failed to kill OpenRGB')
    OPENRGB_CONFIG.mkdir(exist_ok=True)
    (OPENRGB_CONFIG / 'OpenRGB.json').write_text(json.dumps(OPENRGB_SETTINGS), encoding='utf-8')
    command = [OPENRGB_PATH, '--server', '--config', str(OPENRGB_CONFIG)]
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        devices = None
        for _ in range(60):
            time.sleep(10)
            try:
                devices = Devices(OpenRGBClient())
                break
            except Exception:
                logging.debug('OpenRGB not ready yet', exc_info=True)
        if not devices:
            devices = Devices(OpenRGBClient())
        yield devices
    finally:
        try:
            proc.kill()
            logging.info('OpenRGB exited with code %d', proc.wait())
        except Exception:
            logging.exception('Failed to kill OpenRGB')


def hue_range(length: int) -> list[int]:
    return [i * 360 // length for i in range(length)]


def rainbow(hues: list[int]) -> list[RGBColor]:
    shift = int(time.perf_counter() / CYCLE_TIME * 360)
    return [HUES[(hue - shift if CLOCKWISE else hue + shift) % 360] for hue in hues]


def send_to_node(node: hid.device, *packet: int) -> None:
    while node.read(16):  # Skip replies to other programs
        pass
    # A node that gets a packet before it replied to the last one can hang until its USB port is reset
    if node.write([0, *packet]) < 0 or not node.read(16, 1000):
        raise OSError(f'No reply: {node.error()}')


def set_node_colors(node: hid.device, colors: list[RGBColor]) -> None:
    send_to_node(node, 0x38, 0, 2)  # Software mode
    for start in range(0, len(colors), 50):
        part = colors[start:start + 50]
        for channel, values in enumerate(zip(*((color.red, color.green, color.blue) for color in part))):
            send_to_node(node, 0x32, 0, start, len(part), channel, *values)
    send_to_node(node, 0x33, 0xFF)  # Show the colors


def drive_node(path: bytes, hues: list[int]) -> None:
    while True:
        node = hid.device()
        try:
            node.open_path(path)
            node.set_nonblocking(1)
            while True:
                set_node_colors(node, rainbow(hues))
        except Exception:
            logging.exception('Failed to drive %s', path)
        node.close()
        time.sleep(60)


def run() -> None:
    with get_devices() as devices:
        ql_hues: list[int] = sum((hue_range(part) for part in QLFAN_PARTS), [])
        for node, hues in [(devices.case, hue_range(OBSIDIAN_LEDS))] + [(node, ql_hues * 6) for node in devices.nodes]:
            threading.Thread(target=drive_node, args=(node['path'], hues), daemon=True).start()
        while True:
            # Do not wait for a reply here, sometimes OpenRGB does not send one
            devices.cpu.set_colors(rainbow(hue_range(RING_LEDS) + ql_hues * 6), fast=True)
            time.sleep(1 / FPS)


def main() -> None:
    with tempfile.NamedTemporaryFile(mode='w', prefix='bugaled', suffix='.txt', delete=False) as log_file:
        pass
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    handler_stream = logging.StreamHandler(sys.stdout)
    handler_stream.setLevel(logging.DEBUG)
    handler_stream.setFormatter(formatter)
    root.addHandler(handler_stream)
    handler_file = logging.FileHandler(log_file.name)
    handler_file.setLevel(logging.DEBUG)
    handler_file.setFormatter(formatter)
    root.addHandler(handler_file)
    logging.info('Bugaled started')
    try:
        run()
    except Exception:
        logging.exception('Bugaled crashed')
        raise


if __name__ == '__main__':
    main()
