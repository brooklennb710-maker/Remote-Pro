"""Protocol adapters. One controller and one command lock per TV."""
import asyncio
import contextlib
from asyncio import to_thread
import re

from aiowebostv import WebOsClient
from androidtvremote2 import AndroidTVRemote, InvalidAuth
from samsungtvws import SamsungTVWS
import roku_client as roku

TYPES = {'roku':'Roku', 'lg':'LG webOS', 'samsung':'Samsung Tizen',
         'android':'Android / Google TV','ble':'Bluetooth keyboard'}
COMMON = 'up down left right ok back home play rewind forward mute volup voldown chup chdown info power backspace'.split()
ANDROID = dict(zip(COMMON,[19,20,21,22,23,4,3,85,89,90,164,24,25,166,167,165,26,67]),
               source=178,off=223, pause=127, menu=82)
SAMSUNG = dict(zip(COMMON,'UP DOWN LEFT RIGHT ENTER RETURN HOME PLAY REWIND FF MUTE VOLUP VOLDOWN CHUP CHDOWN INFO POWER BACK'.split()),
               source='SOURCE',pause='PAUSE',menu='MENU')
LG = dict(zip(COMMON,'UP DOWN LEFT RIGHT ENTER BACK HOME PLAY REWIND FASTFORWARD MUTE VOLUMEUP VOLUMEDOWN CHANNELUP CHANNELDOWN INFO POWER BACK'.split()),
          source='INPUT',pause='PAUSE',menu='MENU')
SUGGESTIONS = {'com.google.android.youtube.tv':'YouTube','com.netflix.ninja':'Netflix',
               'com.disney.disneyplus':'Disney+', 'com.amazon.amazonvideo.livingroom':'Prime Video',
               'com.hulu.livingroomplus':'Hulu','com.spotify.tv.android':'Spotify'}

def item(i,name):
    return {'id':str(i),'name':str(name)}

class Device:
    def __init__(self, cfg, directory, save):
        self.cfg,self.directory,self.save = cfg,directory,save
        self.kind,self.ip = cfg['kind'],cfg['ip']
        self.lock = asyncio.Lock()
        self.conn = None
        self.pending = False
        self.online = False
        self.notice = ''
        self.timer = None
        self.deadline = 0
        if self.kind=='roku':
            self.conn=roku.Roku(self.ip,cfg.get('port',8060),timeout=2)

    def update(self, **fields):
        if any(self.cfg.get(k)!=v for k,v in fields.items()):
            self.cfg.update(fields)
            self.save()

    def public(self):
        return {k:self.cfg.get(k) for k in ['id','name','kind','ip','favorites','mac']}

    async def disconnect(self):
        c=self.conn
        self.online=self.pending=False
        if self.kind=='roku' or not c:
            return
        self.conn=None
        if self.kind=='samsung':
            await to_thread(c.close)
        elif self.kind=='lg':
            await c.disconnect()
        elif self.kind=='android':
            c.disconnect()
        else:
            c.stop()

    async def connect(self, pair=False, code=''):
        if self.kind=='roku':
            info=await to_thread(self.conn.device_info)
            if 'power-mode' not in info and 'model-name' not in info:
                raise ValueError("No Roku found at this address.")
            self.update(mac=roku.device_mac(info) or self.cfg.get('mac',''))
            self.online=True
            return info
        if self.kind=='ble':
            from bluetooth_hid import Keyboard
            if not self.conn:
                if not pair:
                    raise ValueError("Start Bluetooth in TVs on the PC first.")
                self.conn=Keyboard()
                try:
                    await self.conn.start()
                except BaseException:
                    await self.disconnect()
                    raise
            return
        if self.conn and not pair and self.connected():
            return
        if self.kind=='android' and self.pending and code:
            await self.conn.async_finish_pairing(code.upper())
            self.pending=False
        else:
            await self.disconnect()
            token=self.cfg.get('token') if not pair else None
            if self.kind=='android':
                path=self.directory/self.cfg['id']
                self.conn=AndroidTVRemote("Remote Pro",str(path)+'.crt',str(path)+'.key',self.ip)
                fresh=await self.conn.async_generate_cert_if_missing()
                if pair or fresh:
                    await self.conn.async_start_pairing()
                    self.pending=True
                    return
            elif self.kind=='lg':
                self.conn=WebOsClient(self.ip,client_key=token,connect_timeout=5)
                if not await self.conn.connect():
                    raise ValueError("LG connection closed. Allow Remote Pro on your TV.")
                self.update(token=self.conn.client_key)
            elif self.kind=='samsung':
                def open_tv(port):
                    c=SamsungTVWS(self.ip,port=port,token=token,timeout=25 if pair else 5,
                                  key_press_delay=.08,name="Remote Pro")
                    ws=c.open()
                    ws.settimeout(4)
                    return c
                port=self.cfg.get('port',8002)
                try:
                    self.conn=await to_thread(open_tv,port)
                except ConnectionRefusedError:
                    if port!=8002:
                        raise
                    port=8001
                    self.conn=await to_thread(open_tv,port)
                self.update(token=self.conn.token,port=port)
        if self.kind=='android':
            try:
                await self.conn.async_connect()
            except InvalidAuth:
                raise ValueError("Open TVs and pair this Android TV again.") from None
            c=self.conn
            def available(ok):
                if self.conn is c:
                    self.online=ok
            c.add_is_available_updated_callback(available)
            c.keep_reconnecting()
        self.online=True

    def connected(self):
        if self.kind=='roku':
            return self.online
        if not self.conn:
            return False
        if self.kind=='ble':
            return self.conn.connected()
        if self.kind=='lg':
            return self.conn.is_connected()
        if self.kind=='samsung':
            return self.conn.is_alive()
        return self.online

    async def status(self):
        data={'title':'Ready','detail':TYPES[self.kind]}
        if self.kind=='roku':
            try:
                info=await self.connect()
            except roku.RokuUnreachable:
                self.online=False
                return dict(online=False,title='TV unavailable',detail='Try power or check the TV address.')
            if info.get('power-mode') in ('Standby','PowerOff','DisplayOff','Headless'):
                data.update(title='Standby',detail='Press power to wake')
            else:
                with contextlib.suppress(roku.RokuError):
                    a=await to_thread(self.conn.active_app)
                    data['title']=a.get('screensaver') or a['name'] or 'Home'
                    m=await to_thread(self.conn.media_player)
                    if m['state'] in ('play','pause','playing','paused'):
                        data.update(detail='Paused' if 'paus' in m['state'] else 'Playing',media=m)
        elif self.kind=='ble':
            data.update(title='Keyboard connected' if self.connected() else 'Pair a keyboard' if self.conn else 'Bluetooth off',
                        detail=f"Look for {self.conn.name} on your TV" if self.conn else 'Start Bluetooth in TVs')
        elif not self.connected():
            data.update(title='Disconnected',detail='Open TVs to reconnect')
        elif self.kind=='lg':
            state=self.conn.tv_state
            active=state.current_app_id
            app=state.apps.get(active,{})
            data['title']=app.get('title') or active or 'LG webOS'
            if state.volume is not None:
                data['detail']='Muted' if state.muted else f'Volume {state.volume}'
        elif self.kind=='android':
            active=self.conn.current_app
            data['title']='Standby' if self.conn.is_on is False else SUGGESTIONS.get(active,active or 'Android TV')
            v=self.conn.volume_info
            if v:
                data['detail']='Muted' if v['muted'] else f"Volume {v['level']}"
        data['online']=self.connected()
        return data

    async def send(self,key='',text=''):
        if key=='power' and self.kind=='roku':
            try:
                info=await self.connect()
                key='poweroff' if info.get('power-mode')=='PowerOn' else 'poweron'
            except roku.RokuUnreachable:
                return await self.wake()
        elif self.kind!='roku':
            try:
                await self.connect()
            except Exception:
                if key=='power' and self.cfg.get('mac') and self.kind!='ble':
                    return await self.wake()
                raise
            if self.pending:
                raise ValueError("Finish pairing in TVs first.")
        c=self.conn
        if self.kind=='ble':
            return await c.send(key,text or None)
        if text:
            if self.kind in ('roku','samsung'):
                await to_thread(c.type_text if self.kind=='roku' else c.send_text,text)
            elif self.kind=='android':
                c.send_text(text)
            else:
                await c.request("com.webos.service.ime/insertText",dict(text=text,replace=False))
        elif self.kind=='roku':
            await to_thread(c.press,'poweroff' if key=='off' else key)
        elif self.kind=='android':
            c.send_key_command(ANDROID[key])
        elif self.kind=='samsung':
            await to_thread(c.send_key,'KEY_'+SAMSUNG[key])
        elif self.kind=='lg':
            if key in ('power','off'):
                await c.power_off()
            elif key=='backspace':
                await c.request("com.webos.service.ime/deleteCharacters",{"count":1})
            elif key in ('play','pause','rewind','forward','volup','voldown','chup','chdown'):
                await dict(play=c.play,pause=c.pause,rewind=c.rewind,forward=c.fast_forward,
                           volup=c.volume_up,voldown=c.volume_down,chup=c.channel_up,chdown=c.channel_down)[key]()
            else:
                await c.button(LG[key])

    async def wake(self):
        if not await to_thread(roku.wake_on_lan,self.cfg.get('mac','')):
            raise ValueError("No wake address. Turn the TV on and reconnect, or add its MAC in TVs.")
        return 'Wake signal sent. Allow up to 20 seconds.'

    async def apps(self):
        if self.kind=='android':
            return [item(i,n) for i,n in SUGGESTIONS.items()]
        if self.kind=='ble':
            return []
        if self.kind=='roku':
            return await to_thread(self.conn.apps)
        await self.connect()
        if self.kind=='samsung':
            result=await to_thread(self.conn.app_list)
            return [item(x['appId'],x['name']) for x in result or [] if x.get('appId') and x.get('name')]
        result=[item(a['id'],a['title']) for a in (await self.conn.get_apps() or []) if a.get('id') and a.get('title')]
        with contextlib.suppress(Exception):
            result += [item('input:'+i['id'],i.get('label') or i['id']) for i in (await self.conn.get_inputs() or [])]
        return result

    async def launch(self,appid):
        if not re.fullmatch(r'[\w.:-]{1,150}',appid) or self.kind=='ble':
            raise ValueError("Unsupported app or input.")
        if self.kind=='roku':
            return await to_thread(self.conn.launch,appid)
        await self.connect()
        if self.kind=='android':
            self.conn.send_launch_app_command(appid)
        elif self.kind=='lg':
            if appid.startswith('input:'):
                await self.conn.set_input(appid[6:])
            else:
                await self.conn.launch_app(appid)
        else:
            await to_thread(self.conn.run_app,appid)

    def sleep(self,minutes):
        if self.kind not in ('lg','android','roku') or minutes not in (0,15,30,45,60,90,120):
            raise ValueError("No discrete sleep command is available.")
        if self.timer:
            self.timer.cancel()
        self.notice=''
        self.deadline=asyncio.get_running_loop().time()+minutes*60 if minutes else 0
        async def fire():
            await asyncio.sleep(minutes*60)
            async with self.lock:
                try:
                    await asyncio.wait_for(self.send('off'),10)
                    self.notice='Sleep command sent'
                except Exception:
                    self.notice='Sleep command failed. Check your connection.'
                self.deadline=0
        self.timer=asyncio.create_task(fire()) if minutes else None

