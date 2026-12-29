import json,os,subprocess,sys,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from common import load,owned,expect,winpath,environment,sandbox
class SetupTests(unittest.TestCase):
    def setUp(self):
        trust=tempfile.TemporaryDirectory()
        self.addCleanup(trust.cleanup)
        patched=patch('integrity.TRUST_ROOT',Path(trust.name))
        patched.start();self.addCleanup(patched.stop)
    def config(self,d):
        c=json.loads((ROOT/'config/config.example.json').read_text())
        for k in ('runner','installer','dxvk_dir','data_dir'):c[k]=str(Path(d)/('path with spaces '+k))
        p=Path(d)/'config.json';p.write_text(json.dumps(c));return p
    def test_portable_paths_and_explicit_environment(self):
        with tempfile.TemporaryDirectory()as d:
            c=load(self.config(d));e=environment(c,Path(d))
            self.assertEqual(e['CREALITY_PREFIX_GUARD'],str(c['prefix']))
            self.assertIn('opencl=b',e['WINEDLLOVERRIDES']);self.assertNotIn('ROCR_VISIBLE_DEVICES',e)
            self.assertTrue(winpath(c['prefix']).startswith('Z:\\'))
    def test_opencl_vendor_fix_is_opt_in(self):
        with tempfile.TemporaryDirectory()as d:
            p=self.config(d);c=load(p);e=environment(c,Path(d))
            self.assertNotIn('opencl-vendor.so',e.get('LD_PRELOAD',''));self.assertNotIn('CREALITY_OPENCL_VENDOR_FIX',e)
            raw=json.loads(p.read_text());raw['opencl_vendor_fix']=True;p.write_text(json.dumps(raw))
            e=environment(load(p),Path(d))
            self.assertIn('/run/creality-source/build/opencl-vendor.so',e['LD_PRELOAD'].split(':'))
            self.assertEqual(e['CREALITY_OPENCL_VENDOR_FIX'],'1')
            raw['opencl_vendor_fix']='yes';p.write_text(json.dumps(raw))
            with self.assertRaisesRegex(ValueError,'opencl_vendor_fix'):load(p)
    def test_opencl_vendor_fix_with_old_helpers_is_explained(self):
        import creality
        with tempfile.TemporaryDirectory()as d,patch.object(creality,'ROOT',Path(d)):
            with self.assertRaisesRegex(RuntimeError,'needs newer helper programs'):
                creality.wine({'opencl_vendor_fix':True},Path(d),[])
    def test_dma_copy_engines_default_by_gpu(self):
        with tempfile.TemporaryDirectory()as d:
            c=load(self.config(d))
            for name,value in (('AMD Radeon RX 6800 XT','0'),('AMD Radeon RX 9070 XT','1'),('AMD Radeon RX 9060 XT','1'),('NVIDIA GeForce RTX 5090','0')):
                self.assertEqual(environment({**c,'gpu_name':name},Path(d))['HSA_ENABLE_SDMA'],value)
            self.assertEqual(environment({**c,'gpu_name':'AMD Radeon RX 9070 XT','environment':{'HSA_ENABLE_SDMA':'0'}},Path(d))['HSA_ENABLE_SDMA'],'0')
    def test_unknown_environment_and_relative_paths_rejected(self):
        with tempfile.TemporaryDirectory()as d:
            p=self.config(d);c=json.loads(p.read_text());c['environment']={'LD_PRELOAD':'/bad.so'};p.write_text(json.dumps(c))
            with self.assertRaises(ValueError):load(p)
            c['environment']={};c['runner']='relative';p.write_text(json.dumps(c))
            with self.assertRaises(ValueError):load(p)
    def test_refuse_existing_unowned_data_and_lock_live_session(self):
        with tempfile.TemporaryDirectory()as d:
            c=load(self.config(d));c['data_dir'].mkdir();(c['data_dir']/'user-project').write_text('keep')
            with self.assertRaisesRegex(RuntimeError,'unowned'):owned(c,True)
            (c['data_dir']/'user-project').unlink();lock=owned(c,True)
            with self.assertRaisesRegex(BlockingIOError,'already open'):owned(c)
            lock.close();owned(c).close()
    def test_prefix_symlink_refused_and_changed_hash_rejected(self):
        with tempfile.TemporaryDirectory()as d:
            c=load(self.config(d));owned(c,True).close();c['prefix'].symlink_to(Path(d),target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError,'symlink'):owned(c)
            p=Path(d)/'file';p.write_text('changed')
            with self.assertRaises(RuntimeError):expect(p,'0'*64)
    def test_no_camera_or_network_exposure_in_diagnostics(self):
        with tempfile.TemporaryDirectory()as d:
            c=load(self.config(d));cmd=sandbox(c,Path(d),{},display=False,gpu=False)
            self.assertIn('--unshare-net',cmd);self.assertIn('--clearenv',cmd)
            self.assertNotIn('--dev-bind',cmd);self.assertNotIn('/dev/video0',cmd)
    def test_current_and_earlier_pinned_dxvk_accepted(self):
        import common
        with tempfile.TemporaryDirectory()as d:
            dxvk=Path(d);c={'runner':dxvk,'dxvk_dir':dxvk}
            sets=[{'d3d11.dll':b'new d3d11','dxgi.dll':b'new dxgi'},{'d3d11.dll':b'old d3d11','dxgi.dll':b'old dxgi'}]
            pins=[{n:common.hashlib.sha256(v).hexdigest() for n,v in s.items()} for s in sets]
            lock={'dxvk':pins[0],'dxvk_also_accepted':[{'version':'old',**pins[1]}]}
            with patch.dict(common.LOCK,lock),patch('common.tree_digest',return_value=common.LOCK['runner_tree_sha256']),patch('common.expect'):
                for files in sets:
                    for n,v in files.items():(dxvk/n).write_bytes(v)
                    common.dependencies(c)
                (dxvk/'dxgi.dll').write_bytes(b'new dxgi')
                with self.assertRaisesRegex(RuntimeError,'DXVK'):common.dependencies(c)
    def test_every_pinned_installer_accepted(self):
        import common,re
        for r in common.LOCK['crealityscan']:
            self.assertEqual(set(r),{'version','installer_sha256','sdk_sha256'})
            self.assertTrue(all(re.fullmatch('[0-9a-f]{64}',r[k]) for k in ('installer_sha256','sdk_sha256')))
        with tempfile.TemporaryDirectory()as d:
            d=Path(d);(d/'d3d11.dll').write_bytes(b'd3d11')
            new,old,other=(d/'new.exe',d/'old.exe',d/'other.exe')
            for f in (new,old,other):f.write_bytes(f.name.encode())
            lock={'dxvk':{'d3d11.dll':common.digest(d/'d3d11.dll')},'dxvk_also_accepted':[],
                  'crealityscan':[{'version':v,'installer_sha256':common.digest(f),'sdk_sha256':'0'*64} for v,f in (('4.3.3',new),('4.3.2',old))]}
            with patch.dict(common.LOCK,lock),patch('common.tree_digest',return_value=common.LOCK['runner_tree_sha256']),patch('common.expect'):
                for f in (new,old):common.dependencies({'runner':d,'dxvk_dir':d,'installer':f},installer=True)
                self.assertEqual(common.release(old)['version'],'4.3.2')
                self.assertIsNone(common.release(other))
                with self.assertRaisesRegex(RuntimeError,'other.exe'):common.dependencies({'runner':d,'dxvk_dir':d,'installer':other},installer=True)
    def test_cli_help_from_other_directory(self):
        r=subprocess.run([sys.executable,str(ROOT/'scripts/creality.py'),'--help'],cwd='/tmp',capture_output=True)
        self.assertEqual(r.returncode,0)
    def test_native_offline_suite(self):
        r=subprocess.run([sys.executable,'-m','unittest','discover','-s',str(ROOT/'tools/pika-recorder'),'-p','test_*.py'],cwd='/tmp',capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
if __name__=='__main__':unittest.main()
