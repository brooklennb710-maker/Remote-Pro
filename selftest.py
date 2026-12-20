"""Run with the Remote Pro Python environment. No physical TV needed."""
from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import Mock,AsyncMock,patch
from aiohttp.test_utils import TestServer, TestClient
import bluetooth_hid as hid
from mock_roku import MockRoku
from remote import Hub,Device,new_device
from discovery import classify,private

class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)
        orig=self.folder/'old.json'
        orig.write_text(json.dumps(dict(name='Test',ip='192.168.1.99',shortcuts=[dict(app_id='12',label='Netflix')])))
        self.hub=Hub(self.folder,orig)
        self.device=self.hub.devices[self.hub.selected]
        self.mock=MockRoku().start()
        self.device.conn.host='127.0.0.1'
        self.device.conn.port=self.mock.port
        self.params={'id':self.hub.selected}

    async def asyncTearDown(self):
        await self.hub.close()
        import asyncio
        await asyncio.to_thread(self.mock.stop)
        self.tmp.cleanup()

    async def command(self,op,**kw):
        return await self.hub.command(op,dict(self.params,**kw),True)

    async def test_roku(self):
        self.assertEqual((await self.command('state'))['title'],'Netflix')
        self.assertEqual(len((await self.command('apps'))['apps']),8)
        for key in ['ok','volup','home','power','power']:
            await self.command('key',key=key)
        self.assertEqual(self.mock.keys,['Select','VolumeUp','Home','PowerOff','PowerOn'])
        await self.command('type',text='Test #1')
        self.assertEqual(self.mock.typed,'Test #1')
        await self.command('launch',app='837')
        self.assertEqual(self.mock.active_id,'837')
        await self.command('search',text='moon')
        self.assertEqual(self.mock.searches,['moon'])
        await self.command('timer',minutes=30)
        self.assertGreater((await self.command('state'))['seconds'],1700)
        await self.command('timer',minutes=0)
        self.assertFalse(self.device.deadline)

    async def test_persistence(self):
        self.assertEqual(len(self.device.cfg['favorites']),1)
        await self.command('pin',app='837',name='YouTube')
        loaded=Hub(self.folder)
        self.assertEqual(len(loaded.devices[loaded.selected].cfg['favorites']),2)
        await self.command('pin',app='837',name='YouTube')
        self.assertEqual(len(self.device.cfg['favorites']),1)

    async def test_access(self):
        async with TestClient(TestServer(self.hub.app())) as c:
            post=lambda **h:c.post('/api/list',json={},headers=h)
            headers={'X-Remote':self.hub.admin}
            self.assertEqual((await post()).status,403)
            self.assertEqual((await post(Origin='http://example.org',**headers)).status,403)
            self.assertEqual((await post(**headers)).status,200)
            self.hub.sharekey='test-token'
            with patch.object(self.hub,'access',return_value=False):
                self.assertEqual((await post(**headers)).status,403)
                phone={'X-Remote':self.hub.sharekey}
                self.assertEqual((await post(**phone)).status,200)
                for op in ('remove','edit','pair','share','exit','add','stop','connect','discover'):
                    r=await c.post('/api/'+op,json=self.params,headers=phone)
                    self.assertGreaterEqual(r.status,400)
                r=await c.post('/api/key',json=dict(self.params,key='back'),headers=phone)
                self.assertEqual(r.status,200)
                self.assertEqual(self.mock.keys,['Back'])
                await self.hub.stop_share()
                self.assertEqual((await post(**phone)).status,403)

    async def test_adapters(self):
        def make(kind):
            d=Device(new_device(kind,'192.168.1.23','Example'),self.folder,lambda:None)
            d.conn=Mock()
            d.online=True
            return d
        lg=make('lg')
        lg.conn.button=AsyncMock()
        await lg.send('ok')
        lg.conn.button.assert_awaited_once_with('ENTER')
        samsung=make('samsung')
        await samsung.send('volup')
        samsung.conn.send_key.assert_called_once_with('KEY_VOLUP')
        android=make('android')
        await android.send('home')
        android.conn.send_key_command.assert_called_once_with(3)
        with patch('devices.AndroidTVRemote') as cls:
            c=cls.return_value
            for m in ['async_generate_cert_if_missing','async_start_pairing','async_finish_pairing','async_connect']:
                setattr(c,m,AsyncMock())
            await android.connect(True)
            self.assertTrue(android.pending)
            await android.connect(True,'12ab34')
            c.async_finish_pairing.assert_awaited_once_with('12AB34')
            self.assertFalse(android.pending)
        self.assertEqual(hid.report('ok'),(1,bytes([0,0,40,0,0,0,0,0])))
        self.assertEqual(hid.report('mute'),(2,b'\xe2\x00'))
        self.assertEqual(hid.report(char='Z')[1][:3],bytes([2,0,29]))
        k=hid.Keyboard()
        k.started=True
        client=Mock()
        stream=Mock(subscribed_clients=[client])
        stream.notify_value_async=AsyncMock(return_value=Mock(status=0))
        k.inputs[1]=stream
        await k.send('ok')
        self.assertEqual(stream.notify_value_async.await_count,2)
        self.assertTrue(private('192.168.1.13'))
        self.assertFalse(private('127.0.0.1'))
        self.assertFalse(private('8.8.8.8'))
        self.assertEqual(classify("ST: roku:ecp"),'roku')
        self.assertEqual(classify("Samsung SmartTV"),'samsung')
        self.assertEqual(classify("LG webOS"),'lg')

if __name__=='__main__':
    unittest.main()

