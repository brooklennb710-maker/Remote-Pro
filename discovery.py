"""Local advertisements only. No subnet scanning or fetching advertised URLs."""
import asyncio
import ipaddress
import socket
from zeroconf import IPVersion
from zeroconf.asyncio import AsyncZeroconf,AsyncServiceBrowser
from roku_client import lan_addresses

NETWORKS=[ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]

def private(ip):
    try:
        return any(ipaddress.IPv4Address(ip) in n for n in NETWORKS)
    except ValueError:
        return False

def classify(msg):
    m=msg.lower()
    if 'roku:ecp' in m or 'roku/' in m:
        return 'roku'
    if 'webos' in m or 'lge-com:service:webostv' in m:
        return 'lg'
    if 'samsung' in m and any(word in m for word in ('smarttv','mainTVagent'.lower(),'mediarenderer','tvagent','multiscreen','[tv]')):
        return 'samsung'

async def discover():
    loop=asyncio.get_running_loop()
    found={}
    async def ssdp(local):
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind((local,0))
            s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(local))
            s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_TTL,1)
            s.setblocking(False)
            for st in ['roku:ecp','ssdp:all','urn:schemas-upnp-org:device:MediaRenderer:1','urn:lge-com:service:webos-second-screen:1']:
                msg=f'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: {st}\r\n\r\n'
                await loop.sock_sendto(s,msg.encode(),('239.255.255.250',1900))
            async with asyncio.timeout(3):
                while True:
                    data,(ip,_)=await loop.sock_recvfrom(s,8192)
                    kind=classify(data.decode('ascii','ignore'))
                    if private(ip) and kind:
                        found[kind,ip]=''
    async def mdns():
        z=AsyncZeroconf(ip_version=IPVersion.V4Only)
        jobs=set()
        async def resolve(t,name):
            info=await z.async_get_service_info(t,name,timeout=1400)
            if info:
                for ip in info.parsed_addresses():
                    if private(ip):
                        found['android',ip]=name.split('._androidtvremote2')[0][:52]
        def changed(zeroconf,service_type,name,state_change):
            if len(jobs)<40 and state_change.name!='Removed':
                jobs.add(asyncio.create_task(resolve(service_type,name)))
        try:
            browser=AsyncServiceBrowser(z.zeroconf,'_androidtvremote2._tcp.local.',handlers=[changed])
            await asyncio.sleep(2.5)
            await browser.async_cancel()
            await asyncio.gather(*jobs,return_exceptions=True)
        finally:
            await z.async_close()
    results=await asyncio.gather(mdns(),*(ssdp(ip) for ip in lan_addresses()),return_exceptions=True)
    if not found and all(isinstance(r,Exception) and not isinstance(r,TimeoutError) for r in results):
        raise ValueError("Discovery is unavailable. Check your network or enter the TV address manually.")
    return [dict(kind=k,ip=ip,name=name) for (k,ip),name in found.items()]

