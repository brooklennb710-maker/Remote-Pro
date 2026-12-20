"""Windows BLE HID peripheral. Report references identify the two input streams."""
import asyncio
import socket
import uuid
from winrt.windows.devices.bluetooth import BluetoothAdapter
from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCharacteristicProperties as Props, GattProtectionLevel as Protection,
    GattServiceProvider as Provider, GattLocalCharacteristicParameters as Parameters,
    GattLocalDescriptorParameters as Descriptor, GattServiceProviderAdvertisingParameters as Advertising)
from winrt.windows.storage.streams import DataWriter

REPORT_MAP = bytes.fromhex("""
05 01 09 06 A1 01 85 01
05 07 19 E0 29 E7 15 00 25 01 75 01 95 08 81 02
95 01 75 08 81 01
95 06 75 08 15 00 25 65 05 07 19 00 29 65 81 00 C0
05 0C 09 01 A1 01 85 02 15 00 26 FF 03 19 00 2A FF 03
75 10 95 01 81 00 C0
""")
KEYS = dict(up=82, down=81, left=80, right=79, ok=40, back=41, backspace=42)
MEDIA = dict(home=0x223, play=0xcd, rewind=0xb4, forward=0xb3, mute=0xe2,
             volup=0xe9, voldown=0xea, chup=0x9c, chdown=0x9d, info=0x40, power=0x30)
NORMAL = "abcdefghijklmnopqrstuvwxyz1234567890\n\x1b\b\t -=[]\\#;'',./"
SHIFTED = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ!@#$%^&*()     _+{}|~:"~<>?'
TABLE = {c:(0, i+4) for i,c in enumerate(NORMAL)}
TABLE.update({c:(2,i+4) for i,c in enumerate(SHIFTED) if c!=' '})
TABLE.update({"'":(0,52), chr(96):(0,53), "#":(2,32)})

def report(key=None, char=None):
    if char is not None:
        mod, code = TABLE[char]
    elif key in MEDIA:
        return 2, MEDIA[key].to_bytes(2,'little')
    else:
        mod, code = 0, KEYS[key]
    return 1, bytes([mod,0,code,0,0,0,0,0])

def uid(n):
    return uuid.UUID(f"0000{n:04x}-0000-1000-8000-00805f9b34fb")

def buffer(data):
    w = DataWriter()
    w.write_bytes(data)
    return w.detach_buffer()

def check(result):
    if result.error:
        raise RuntimeError(f"Windows Bluetooth service error {result.error.name}. Check the adapter and pairing settings.")
    return result

class Keyboard:
    def __init__(self):
        self.provider = None
        self.inputs = {}
        self.name = socket.gethostname()
        self.started = False

    async def prepare(self):
        adapter = await BluetoothAdapter.get_default_async()
        if not adapter or not adapter.is_peripheral_role_supported:
            raise RuntimeError("This PC needs a Bluetooth adapter with LE peripheral support.")
        self.provider = check(await Provider.create_async(uid(0x1812))).service_provider
        async def add(n, flags, data=None, secure=True):
            p = Parameters()
            p.characteristic_properties = flags
            if secure:
                p.read_protection_level = p.write_protection_level = Protection.ENCRYPTION_REQUIRED
            if data is not None:
                p.static_value = buffer(data)
            c = await self.provider.service.create_characteristic_async(uid(n),p)
            return check(c).characteristic
        await add(0x2a4a, Props.READ, bytes([0x11,1,0,2]), False)
        await add(0x2a4b, Props.READ, REPORT_MAP)
        self.control = await add(0x2a4c, Props.WRITE_WITHOUT_RESPONSE)
        self.control.add_write_requested(self.on_control)
        for rid,size in [(1,8),(2,2)]:
            c = await add(0x2a4d, Props.READ | Props.NOTIFY, bytes(size))
            desc = Descriptor()
            desc.static_value = buffer(bytes([rid,1]))
            desc.read_protection_level = Protection.ENCRYPTION_REQUIRED
            check(await c.create_descriptor_async(uid(0x2908),desc))
            self.inputs[rid] = c

    def on_control(self, sender, args):
        d = args.get_deferral()
        async def handle():
            try:
                await args.get_request_async()
            finally:
                d.complete()
        asyncio.run_coroutine_threadsafe(handle(),self.loop)

    async def start(self):
        self.loop = asyncio.get_running_loop()
        if not self.provider:
            await self.prepare()
        params = Advertising()
        params.is_connectable = params.is_discoverable = True
        self.provider.start_advertising(params)
        self.started = True
        await asyncio.sleep(.45)
        if self.provider.advertisement_status.name in ('ABORTED','STOPPED'):
            raise RuntimeError("Bluetooth could not start. Enable Bluetooth in Windows and try again.")

    def stop(self):
        if self.started:
            self.provider.stop_advertising()
        self.started = False
        self.inputs.clear()
        self.provider = self.control = None

    def connected(self):
        return self.started and len(self.inputs[1].subscribed_clients)==1

    async def send(self, key=None, text=None):
        if text and any(c not in TABLE for c in text):
            raise ValueError("Bluetooth typing supports US keyboard characters only.")
        for char in text or [None]:
            rid,data = report(key,char)
            stream = self.inputs[rid]
            clients = list(stream.subscribed_clients)
            if len(clients)!=1 or not self.connected():
                raise ValueError("Connect one TV keyboard receiver. Some TVs do not accept media keys.")
            client = clients[0]
            if client.session.device_id.id != self.inputs[1].subscribed_clients[0].session.device_id.id:
                raise ValueError("Disconnect other Bluetooth receivers first.")
            async def notify(payload):
                res = await stream.notify_value_async(buffer(payload),client)
                if res.status:
                    raise ValueError("Bluetooth delivery failed. Reconnect on the TV.")
            try:
                await notify(data)
                await asyncio.sleep(.035)
            finally:
                await notify(bytes(len(data)))
            await asyncio.sleep(.025)

