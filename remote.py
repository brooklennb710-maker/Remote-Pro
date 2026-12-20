"""Remote Pro desktop launcher and local HTTP API."""
import asyncio
import base64
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
import webbrowser
import qrcode
from qrcode.image.svg import SvgPathImage
from aiohttp import web,ClientSession,ClientTimeout
from devices import Device,TYPES,COMMON,item
from discovery import discover,private
import roku_client as roku

ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv("LOCALAPPDATA",ROOT))/"RemotePro"
PORT=8773
OLD=Path.home()/"Documents"/"Strata"/"Workspace"/"roku-remote"/"config.json"

def new_device(kind,ip,name,mac=''):
    return dict(id=secrets.token_hex(8),kind=kind,ip=ip,name=name or TYPES[kind],
                favorites=[],mac=mac)

class Hub:
    def __init__(self,folder,old=OLD):
        self.folder=folder
        folder.mkdir(exist_ok=True,parents=True)
        self.path=folder/'devices.json'
        self.devices={}
        self.selected=''
        self.share=None
        self.sharekey=self.lan=''
        self.exit=asyncio.Event()
        self.last=time.monotonic()
        self.admin=secrets.token_urlsafe(28)
        self.manage=asyncio.Lock()
        if self.path.exists():
            saved=json.loads(self.path.read_text(encoding="utf-8"))
            for cfg in saved['devices']:
                self.devices[cfg['id']]=Device(cfg,folder,self.save)
            self.selected=saved['selected']
        elif old.exists():
            orig=json.loads(old.read_text(encoding="utf-8-sig"))
            if private(orig.get('ip','')):
                cfg=new_device('roku',orig['ip'],orig.get('name','Roku'),orig.get('mac',''))
                cfg['favorites']=[item(a['app_id'],a['label']) for a in orig.get('shortcuts',[]) if a.get('app_id')]
                self.selected=cfg['id']
                self.devices[self.selected]=Device(cfg,folder,self.save)
                self.save()

    def save(self):
        data=dict(selected=self.selected,devices=[d.cfg for d in self.devices.values()])
        temp=self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(data,indent=2),encoding='utf-8')
        temp.replace(self.path)

    async def stop_share(self):
        self.sharekey=self.lan=''
        if self.share:
            await self.share.stop()
            self.share=None

    async def close(self):
        await self.stop_share()
        for d in self.devices.values():
            if d.timer:
                d.timer.cancel()
            with contextlib.suppress(Exception):
                await d.disconnect()

    async def sharing(self,enable):
        if not enable:
            await self.stop_share()
            return {}
        if not self.share:
            ips=roku.lan_addresses()
            if not ips:
                raise ValueError('Connect the PC to your home network first.')
            # A VPN or VM may have Windows' default route. Prefer the home TV interface.
            tv = self.devices.get(self.selected)
            reference = tv.ip if tv and tv.ip else next((d.ip for d in self.devices.values() if d.ip),'')
            preferred = next((ip for ip in ips if ip.startswith('192.168.')),ips[0])
            if reference:
                with contextlib.suppress(OSError),socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
                    probe.connect((reference,9))
                    addr = probe.getsockname()[0]
                    if addr in ips:
                        preferred=addr
            site=web.TCPSite(self.runner,preferred,PORT)
            await site.start()
            self.share=site
            self.lan=preferred
            self.sharekey=secrets.token_urlsafe(24)
        url=f'http://{self.lan}:{PORT}/#{self.sharekey}'
        out=io.BytesIO()
        qrcode.make(url,image_factory=SvgPathImage).save(out)
        return dict(url=url,qr=base64.b64encode(out.getvalue()).decode())

    async def setup(self,p):
        kind=p['kind']
        if kind not in TYPES:
            raise ValueError('Choose a supported system.')
        ip='' if kind=='ble' else p['ip'].strip()
        if kind!='ble' and not private(ip):
            raise ValueError('Enter a private IPv4 address, for example 192.168.1.20.')
        name=p.get('name','').strip()[:52]
        mac=roku.normalize_mac(p.get('mac',''))
        if p.get('mac') and not mac:
            raise ValueError('Enter a valid MAC address.')
        device=next((d for d in self.devices.values() if d.ip==ip and d.kind==kind),None)
        if not device:
            cfg=new_device(kind,ip,name,mac)
            device=Device(cfg,self.folder,self.save)
            self.devices[cfg['id']]=device
        if name:
            device.cfg['name']=name
        if mac:
            device.cfg['mac']=mac
        self.save()
        return await self.pair(device,True,p.get('code',''))

    async def pair(self,d,pair,code):
        async with d.lock:
            try:
                async with asyncio.timeout(38):
                    info=await d.connect(pair,code)
                    if d.kind=='roku' and d.cfg['name']=='Roku':
                        d.update(name=roku.device_name(info))
            except BaseException:
                await d.disconnect()
                raise
            if d.pending:
                return dict(pin=d.cfg['id'])
            self.selected=d.cfg['id']
            self.save()
            return dict(selected=self.selected,computer=socket.gethostname() if d.kind=='ble' else '')

    async def command(self,op,p,local):
        if op=='list':
            return dict(devices=[d.public() for d in self.devices.values()],selected=self.selected,
                        local=local,sharing=bool(self.share),types=TYPES,computer=socket.gethostname() if local else '')
        if local and op=='discover':
            return dict(results=await discover())
        if local and op in ('add','share','exit'):
            async with self.manage:
                if op=='add':
                    return await self.setup(p)
                if op=='share':
                    return await self.sharing(p['enable'])
                self.exit.set()
                return {}
        d=self.devices.get(p.get('id'))
        if not d:
            raise ValueError('Choose a saved TV first.')
        if op=='state':
            async with d.lock:
                data=await d.status()
            data.update(seconds=max(0,round(d.deadline-asyncio.get_running_loop().time())),
                        notice=d.notice,advertising=d.kind=='ble' and bool(d.conn))
            return data
        if local and op in ('connect','pair','remove','stop','edit'):
            async with self.manage:
                if op in ('connect','pair'):
                    return await self.pair(d,op=='pair' or d.kind=='ble',p.get('code',''))
                async with d.lock:
                    if op=='edit':
                        mac=roku.normalize_mac(p.get('mac',''))
                        if p.get('mac') and not mac:
                            raise ValueError("Check the MAC address.")
                        ip=p.get('ip',d.ip).strip()
                        if d.kind!='ble' and ip!=d.ip:
                            if not private(ip):
                                raise ValueError("Check the private IP address.")
                            if any(t.ip==ip and t.kind==d.kind for t in self.devices.values()):
                                raise ValueError("That TV is already saved.")
                            await d.disconnect()
                            d.ip=d.cfg['ip']=ip
                            if d.kind=='roku':
                                d.conn=roku.Roku(ip,timeout=2)
                        d.update(name=p['name'].strip()[:52] or TYPES[d.kind],mac=mac,ip=d.ip)
                        self.save()
                        return {}
                    await d.disconnect()
                    if op=='remove':
                        if d.timer:
                            d.timer.cancel()
                        del self.devices[d.cfg['id']]
                        if self.selected==d.cfg['id']:
                            self.selected=next(iter(self.devices),'')
                        if d.kind=='android':
                            for ext in ('.crt','.key'):
                                (self.folder/(d.cfg['id']+ext)).unlink(missing_ok=True)
                        self.save()
                    return {}
        if op=='select':
            if local:
                self.selected=d.cfg['id']
                self.save()
            return {}
        async with d.lock, asyncio.timeout(25):
            if self.devices.get(d.cfg['id']) is not d:
                raise ValueError("Select a saved TV.")
            if op=='key':
                k=p['key']
                extra={'roku':['replay','findremote'],'android':['menu','source','pause'],
                       'lg':['menu','source','pause'],'samsung':['menu','source','pause']}
                if k not in COMMON+extra.get(d.kind,[]):
                    raise ValueError("Unsupported key.")
                return dict(message=await d.send(k))
            if op=='type' and 0<len(p['text'])<=180:
                await d.send(text=p['text'])
            elif op=='search' and d.kind=='roku':
                await asyncio.to_thread(d.conn.search,p['text'][:180])
            elif op=='wake':
                return dict(message=await d.wake())
            elif op=='apps':
                return dict(apps=await d.apps())
            elif op=='launch':
                await d.launch(p['app'])
            elif op=='pin':
                fav=d.cfg['favorites']
                entries=[x for x in fav if x['id']!=p['app']]
                if len(entries)==len(fav):
                    if len(entries)>=12:
                        raise ValueError('Unpin a favorite first. You can keep up to 12.')
                    entries.append(item(p['app'][:150],p['name'][:80]))
                d.update(favorites=entries)
                return dict(favorites=entries)
            elif op=='timer':
                d.sleep(int(p['minutes']))
            else:
                raise ValueError('Unknown or unavailable command.')
        return {}

    def access(self,r):
        addr,port=r.transport.get_extra_info("sockname")[:2]
        local=addr=='127.0.0.1' and r.remote=='127.0.0.1'
        if r.host!=f'{addr}:{port}' or (not local and (addr!=self.lan or not private(r.remote))):
            raise web.HTTPForbidden()
        if r.headers.get('Origin',f'http://{r.host}')!=f'http://{r.host}':
            raise web.HTTPForbidden()
        return local

    async def page(self,r):
        self.access(r)
        path=r.match_info.get('file') or 'index.html'
        return web.FileResponse(ROOT/path,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
          'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"})

    async def api(self,r):
        local=self.access(r)
        op=r.match_info['op']
        if r.content_type!='application/json':
            raise web.HTTPForbidden()
        if op=='reopen' and local and r.headers.get('X-Remote')=='desktop' and 'Origin' not in r.headers:
            return web.json_response(dict(token=self.admin))
        key=self.admin if local else self.sharekey
        if not key or not secrets.compare_digest(r.headers.get('X-Remote',''),key):
            raise web.HTTPForbidden()
        self.last=time.monotonic()
        try:
            result=await self.command(op,await r.json(),local)
            return web.json_response(result)
        except Exception as e:
            if isinstance(e,(ValueError,roku.RokuError,RuntimeError)) and str(e):
                msg=str(e)[:300]
            elif isinstance(e,TimeoutError):
                msg='TV timed out. Check the address and accept any prompt on screen.'
            else:
                msg=f'{type(e).__name__}. Check the TV is on and on the same network. Try pairing again.'
            return web.json_response(dict(error=msg),status=400)

    def app(self):
        app=web.Application(client_max_size=8192)
        app.router.add_get('/',self.page)
        app.router.add_get(r'/{file:app\.js|style\.css|landscape\.svg|icon\.ico}',self.page)
        app.router.add_post('/api/{op}',self.api)
        return app

def window(url):
    for path in (r'Microsoft\Edge\Application\msedge.exe',r'Google\Chrome\Application\chrome.exe'):
        for var in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
            exe=Path(os.environ.get(var,''))/path
            if exe.is_file():
                return subprocess.Popen([str(exe),'--app='+url,'--user-data-dir='+str(DATA/'window'),
                    '--no-first-run','--no-default-browser-check','--window-size=974,784','--disable-sync',
                    '--disable-extensions','--disable-background-networking','--disk-cache-size=5242880'])
    webbrowser.open(url)

async def main():
    url=f'http://127.0.0.1:{PORT}/'
    hub=Hub(DATA)
    hub.runner=web.AppRunner(hub.app(),access_log=None)
    await hub.runner.setup()
    try:
        await web.TCPSite(hub.runner,'127.0.0.1',PORT).start()
    except OSError:
        async with ClientSession(timeout=ClientTimeout(total=3)) as client:
            async with client.post(url+'api/reopen',headers={'X-Remote':'desktop'},json={}) as r:
                token=(await r.json())['token']
                if not re.fullmatch('[a-zA-Z0-9_-]{38}',token):
                    raise ValueError('Another program is using port 8773.')
                window(url+'#'+token)
                return
    try:
        window(url+'#'+hub.admin)
        while not hub.exit.is_set():
            try:
                await asyncio.wait_for(hub.exit.wait(),4)
            except TimeoutError:
                if time.monotonic()-hub.last>95 and not any(d.deadline for d in hub.devices.values()):
                    break
    finally:
        await hub.close()
        await hub.runner.cleanup()

if __name__=='__main__':
    try:
        asyncio.run(main())
    except Exception as e:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0,str(e),'Remote Pro could not start',16)

