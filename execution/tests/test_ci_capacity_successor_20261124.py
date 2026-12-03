import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from execution import ci_capacity_successor as m


class CapacitySuccessorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git('init','-q'); self.git('config','user.name','Fixture'); self.git('config','user.email','fixture@example.invalid')
        prefix=b'jobs:\n  worker:\n    timeout-minutes: '
        shard=b'\n        shard: [0, 1, 2, 3]\n'
        self.originals={m.ALIGN:prefix+b'10'+shard+b'        # across four shards\n          groups = [tests[i::4] for i in range(4)]\n  alignment:\n    timeout-minutes: 10\n    # keep final\n',m.EXHAUSTIVE:prefix+b'25'+shard+b'          shard_count=4\n  exhaustive:\n    timeout-minutes: 25\n    # keep final\n'}
        for p,data in self.originals.items():
            path=self.root/p;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        self.git('add','.');self.git('commit','-qm','base');self.base=self.git('rev-parse','HEAD').decode().strip()
        self.pins={p:hashlib.sha256(data).hexdigest() for p,data in self.originals.items()}
        for p,data in self.originals.items(): (self.root/p).write_bytes(m.capacity_bytes(p,data))
        self.git('add','.');self.git('commit','-qm','capacity');self.candidate=self.git('rev-parse','HEAD').decode().strip()
    def git(self,*a): return subprocess.check_output(['git',*a],cwd=self.root,stderr=subprocess.PIPE)
    def verify(self): return m._verify(self.root,self.base,self.candidate,self.pins)
    def test_exact_transition(self): self.assertEqual(self.originals,self.verify())
    def test_final_jobs_identical(self):
        for path,boundary in [(m.ALIGN,b'  alignment:\n'),(m.EXHAUSTIVE,b'  exhaustive:\n')]:
            self.assertEqual(self.originals[path].split(boundary)[1],(self.root/path).read_bytes().split(boundary)[1])
    def test_live_tamper_after_success(self):
        self.verify();p=self.root/m.ALIGN;p.write_bytes(p.read_bytes()+b'# tamper\n')
        with self.assertRaises(AssertionError):self.verify()
    def test_committed_retouch_with_restored_worktree(self):
        p=self.root/m.ALIGN;good=p.read_bytes();p.write_bytes(good+b'# tamper\n');self.git('commit','-qam','tamper');p.write_bytes(good)
        with self.assertRaises(AssertionError):self.verify()
    def test_wrong_pin(self):
        self.pins[m.ALIGN]='0'*64
        with self.assertRaises(AssertionError):self.verify()
    def test_wrong_candidate_parent(self):
        self.git('commit','--allow-empty','-qm','extra');self.candidate=self.git('rev-parse','HEAD').decode().strip()
        with self.assertRaises(AssertionError):self.verify()
    def test_candidate_not_ancestor(self):
        self.git('checkout','--detach',self.base)
        with self.assertRaises(subprocess.CalledProcessError):self.verify()
    def test_extra_candidate_path(self):
        (self.root/'extra').write_text('x');self.git('add','extra');self.git('commit','--amend','--no-edit','-q');self.candidate=self.git('rev-parse','HEAD').decode().strip()
        with self.assertRaises(AssertionError):self.verify()
    def test_unapproved_candidate_byte(self):
        p=self.root/m.ALIGN;p.write_bytes(p.read_bytes()+b'# extra\n');self.git('commit','-qam','tamper','--amend');self.candidate=self.git('rev-parse','HEAD').decode().strip()
        with self.assertRaises(AssertionError):self.verify()
    def test_symlink(self):
        p=self.root/m.ALIGN;copy=self.root/'copy';copy.write_bytes(p.read_bytes());p.unlink();p.symlink_to(copy)
        with self.assertRaises(AssertionError):self.verify()
    def test_unknown_path(self):
        with self.assertRaises(AssertionError):m.capacity_bytes('other',b'')
    def test_duplicate_old_token(self):
        old=self.originals[m.ALIGN].replace(b'  alignment:\n',b'    timeout-minutes: 10\n  alignment:\n')
        with self.assertRaises(AssertionError):m.capacity_bytes(m.ALIGN,old)
    def test_unbound_ref(self):
        self.candidate='HEAD'
        with self.assertRaises(AssertionError):self.verify()

    def extend_margin(self):
        original = b'jobs:\n  root_regressions:\n    timeout-minutes: 35\n  sync_generations:\n    timeout-minutes: 35\n  full_gate:\n    timeout-minutes: 45\n'
        (self.root/m.V1025).write_bytes(original)
        self.git('add','.');self.git('commit','-qm','margin baseline')
        parent=self.git('rev-parse','HEAD').decode().strip()
        for name in (*self.originals,m.V1025):
            path=self.root/name;path.write_bytes(m.margin_bytes(name,path.read_bytes()))
        self.git('commit','-qam','margin only')
        successor=self.git('rev-parse','HEAD').decode().strip()
        return parent,successor,hashlib.sha256(original).hexdigest()

    def verify_margin(self, margin):
        return m._verify(self.root,self.base,self.candidate,self.pins,margin=margin)

    def test_margin_exact_transition(self):
        margin=self.extend_margin()
        self.assertEqual(self.originals,self.verify_margin(margin))
        for name in (*self.originals,m.V1025):
            current=(self.root/name).read_bytes()
            previous=self.git('show',margin[0]+':'+name)
            self.assertEqual(m.margin_bytes(name,previous),current)
            self.assertEqual(previous,current.replace(b'    timeout-minutes: 75\n',b'    timeout-minutes: '+(b'35' if name==m.V1025 else b'45')+b'\n'))

    def test_margin_live_tamper(self):
        margin=self.extend_margin();self.verify_margin(margin)
        p=self.root/m.V1025;p.write_bytes(p.read_bytes()+b'# tamper\n')
        with self.assertRaises(AssertionError):self.verify_margin(margin)

    def test_margin_wrong_v1025_pin(self):
        parent,candidate,_=self.extend_margin()
        with self.assertRaises(AssertionError):self.verify_margin((parent,candidate,'0'*64))

    def test_margin_wrong_parent(self):
        _,candidate,pin=self.extend_margin()
        with self.assertRaises(AssertionError):self.verify_margin((self.candidate,candidate,pin))

    def test_margin_extra_path(self):
        parent,_,pin=self.extend_margin()
        (self.root/'extra').write_text('unreviewed');self.git('add','extra');self.git('commit','--amend','--no-edit','-q')
        with self.assertRaises(AssertionError):self.verify_margin((parent,self.git('rev-parse','HEAD').decode().strip(),pin))

    def test_margin_rejects_final_gate_change(self):
        parent,_,pin=self.extend_margin()
        p=self.root/m.V1025;p.write_bytes(p.read_bytes().replace(b'    timeout-minutes: 45\n',b'    timeout-minutes: 75\n'))
        self.git('commit','-qam','final tamper','--amend')
        with self.assertRaises(AssertionError):self.verify_margin((parent,self.git('rev-parse','HEAD').decode().strip(),pin))

    def test_freshness_exact_insertion_and_tamper(self):
        start = b'          # V1039 already has an immutable, exact V1040 promo-date successor proof.\n'
        end = b"          if relevant:\n              print('TABLET_GPT_SYNC_STALE', flush=True)"
        original = b'prefix\n' + end + b'\noriginal rejection\n'
        updated = original.replace(end, start + b'          # proof\n' + end)
        digest = lambda value: hashlib.sha256(value).hexdigest()
        self.assertEqual(updated, m._freshness_bytes(original, updated, digest(original), digest(updated)))
        for bad in (updated + b'# tamper', updated.replace(b'original rejection', b'weakened'),
                    updated.replace(start, start * 2)):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                m._freshness_bytes(original, bad, digest(original), digest(bad))
        with self.assertRaises(AssertionError):
            m._freshness_bytes(original, updated, '0'*64, digest(updated))
        with self.assertRaises(AssertionError):
            m._freshness_bytes(original, updated, digest(original), '0'*64)


class PartitionSuccessorTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.git('init','-q')
        self.git('config','user.name','Fixture')
        self.git('config','user.email','fixture@example.invalid')
        self.old = {m.V1025: b'old workflow\n',
                    m.PARTITION_HELPER: b'def capacity_bytes(path, original):\n    pass\n',
                    m.PARTITION_TEST: b'old test\n'}
        self.new = {m.V1025: b'new workflow\n',
                    m.PARTITION_HELPER: m.PARTITION_MARKER + b'# exact implementation\n' + self.old[m.PARTITION_HELPER],
                    m.PARTITION_TEST: b'new test\n'}
        self.write(self.old)
        self.fresh = self.commit('baseline')
        self.parent = self.fresh
        self.write(self.new)
        self.successor = self.commit('candidate')
        self.pins = {n: (self.digest(self.old[n]), self.digest(self.new[n]),
                         self.git('rev-parse',self.successor+':'+n).decode().strip()) for n in self.old}
        p = self.root / m.PARTITION_HELPER
        p.write_bytes(p.read_bytes() + b'# verifier extension\n')
        self.commit('proof extension')

    def digest(self, data):
        return hashlib.sha256(data).hexdigest()

    def git(self, *args):
        return subprocess.check_output(['git','--no-replace-objects',*args], cwd=self.root, stderr=subprocess.PIPE)

    def write(self, files):
        for n, data in files.items():
            p = self.root / n
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
        (self.root/'integrity_manifest.json').write_text(json.dumps({'version':2,'files':{
            n:{'sha256':self.digest(data),'bytes':len(data)} for n,data in files.items()}}))

    def commit(self, message):
        self.git('add','.')
        self.git('commit','-qm',message)
        return self.git('rev-parse','HEAD').decode().strip()

    def verify(self):
        return m._partition_successor(self.root, self.git, {m.V1025:self.old[m.V1025]},
                                      self.fresh, (self.parent,self.successor,self.pins))

    def test_exact_chain(self):
        self.assertEqual(self.new[m.V1025], self.verify())

    def test_wrong_pin(self):
        old, new, blob = self.pins[m.V1025]
        self.pins[m.V1025] = (old,'0'*64,blob)
        with self.assertRaises(AssertionError):
            self.verify()

    def test_missing_ancestry(self):
        self.git('checkout','--detach',self.parent)
        with self.assertRaises(subprocess.CalledProcessError):
            self.verify()

    def test_live_tamper(self):
        (self.root/m.PARTITION_TEST).write_bytes(b'bad')
        with self.assertRaises(AssertionError):
            self.verify()

    def test_committed_retouch(self):
        (self.root/m.V1025).write_bytes(b'bad')
        self.commit('tamper')
        with self.assertRaises(AssertionError):
            self.verify()

    def test_helper_implementation_tamper(self):
        p = self.root / m.PARTITION_HELPER
        p.write_bytes(p.read_bytes().replace(b'# exact implementation',b'# tampered'))
        self.commit('tamper')
        with self.assertRaises(AssertionError):
            self.verify()

    def test_wrong_parent(self):
        self.parent = self.successor
        with self.assertRaises(AssertionError):
            self.verify()


if __name__=='__main__':unittest.main()
