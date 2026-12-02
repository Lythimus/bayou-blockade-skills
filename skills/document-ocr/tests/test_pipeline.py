"""Tests for the local OCR tier's chunking, watchdog, lock and machine profile.

Real models never run: stub `surya_ocr` and `mineru` scripts go first on PATH (backend-local.sh
calls them directly when they are found there) and behave as each test asks. The merge and
render steps are the real scripts.

Run: python3 -B -m unittest discover -s skills/document-ocr/tests
"""
import hashlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
BACKEND_LOCAL = os.path.join(SKILL, "lib", "backend-local.sh")
PIPELINE = os.path.join(SKILL, "ocr-pipeline.sh")
BASH = os.environ.get("TEST_BASH", shutil.which("bash"))


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SKILL, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


profile_mod = load("machine_profile", "machine-profile.py")
join_mod = load("join_surya_chunks", "join-surya-chunks.py")
count_mod = load("pdf_page_count", "pdf-page-count.py")


def make_pdf(path, pages):
    """A valid, blank, letter-size PDF with a correct xref table."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (
                " ".join(f"{3 + i} 0 R" for i in range(pages)), pages)]
    objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>"] * pages
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(out)


def read_json(path):
    with open(path) as f:
        return json.load(f)


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


def alias(stem):
    return "s" + hashlib.md5(stem.encode()).hexdigest()


STUB_SURYA = textwrap.dedent('''\
    #!/usr/bin/env python3
    """Stand-in for surya_ocr. STUB_MODE: ok | hang | hang_ignore_term | alloc | oom | slow_ticking."""
    import json, os, re, signal, sys, time
    args = sys.argv[1:]
    pdf = args[0]
    def opt(name, default=None):
        return int(args[args.index(name) + 1]) if name in args else default
    start, maxp = opt("--start_page", 0), opt("--max")
    results_dir = args[args.index("--results_dir") + 1]
    with open(os.environ["STUB_CALLS"], "a") as f:
        f.write(json.dumps({"pdf": os.path.basename(pdf), "start": start, "max": maxp, "pid": os.getpid()}) + "\\n")
    mode = os.environ.get("STUB_MODE", "ok")
    hang_for = os.environ.get("STUB_HANG_PDF")
    if hang_for and os.path.basename(pdf) != hang_for:
        mode = "ok"
    if mode == "hang_ignore_term":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if mode.startswith("hang"):
        while True:
            time.sleep(1)
    if mode == "slow_ticking":
        for i in range(6):
            print(f"Recognizing Text: {i}/6", file=sys.stderr, flush=True)
            time.sleep(1)
    if mode == "oom":
        print("RuntimeError: MPS backend out of memory (MPS allocated: 2.29 GB, other allocations: "
              "3.56 GB, max allowed: 5.92 GB). Tried to allocate 256.00 MB on private pool.", file=sys.stderr)
        sys.exit(1)
    if mode == "alloc":
        blob = bytearray(300 * 1024 * 1024)
        for i in range(0, len(blob), 4096):
            blob[i] = 1
        time.sleep(60)
    total = len(re.findall(rb"/Type /Page(?![a-zA-Z])", open(pdf, "rb").read()))
    end = total if maxp is None else min(total, start + maxp)
    name = os.path.basename(pdf).split(".")[0]
    pages = []
    for i, p in enumerate(range(start, end), 1):
        line = {"polygon": [[10, 10], [200, 10], [200, 30], [10, 30]], "bbox": [10, 10, 200, 30],
                "confidence": 0.99, "text": f"text of page {p + 1}"}
        pages.append({"text_lines": [line], "languages": ["en"], "image_bbox": [0, 0, 816, 1056], "page": i})
    os.makedirs(os.path.join(results_dir, name), exist_ok=True)
    with open(os.path.join(results_dir, name, "results.json"), "w") as f:
        json.dump({name: pages}, f)
''')

STUB_MINERU = "#!/bin/sh\nexit 0\n"


class PipelineCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dococr-test-")
        self.bin = os.path.join(self.tmp, "bin")
        self.inp = os.path.join(self.tmp, "in")
        self.out = os.path.join(self.tmp, "out")
        self.work = os.path.join(self.tmp, "work")
        for d in (self.bin, self.inp):
            os.makedirs(d)
        for name, body in (("surya_ocr", STUB_SURYA), ("mineru", STUB_MINERU)):
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write(body)
            os.chmod(p, 0o755)
        self.calls = os.path.join(self.tmp, "calls.jsonl")
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.communicate()
        for c in self.read_calls():
            try:
                os.kill(c["pid"], signal.SIGKILL)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, **extra):
        env = dict(os.environ)
        env.update({
            "PATH": self.bin + os.pathsep + env.get("PATH", ""),
            "STUB_CALLS": self.calls,
            "OCR_DEVICE": "cpu",
            "RUN_CHILD_POLL": "1",
        })
        for k in ("SURYA_CHUNK_PAGES", "OCR_MAX_MEM_MB", "SURYA_CHUNK_TIMEOUT", "SURYA_STALL_SECS",
                  "RECOGNITION_BATCH_SIZE", "STUB_MODE", "STUB_HANG_PDF"):
            env.pop(k, None)
        env.update({k: str(v) for k, v in extra.items()})
        return env

    def read_calls(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as f:
            return [json.loads(l) for l in f if l.strip()]

    def run_local(self, timeout=120, **env):
        return subprocess.run([BASH, BACKEND_LOCAL, self.inp, self.out, self.work],
                              capture_output=True, text=True, timeout=timeout, env=self.env(**env))

    def start_local(self, **env):
        p = subprocess.Popen([BASH, BACKEND_LOCAL, self.inp, self.out, self.work],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env(**env))
        self.procs.append(p)
        return p

    def wait_for(self, cond, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.2)
        return False

    def assert_stubs_gone(self):
        for c in self.read_calls():
            alive = True
            try:
                os.kill(c["pid"], 0)
            except OSError:
                alive = False
            self.assertFalse(alive, f"stub surya_ocr pid {c['pid']} still running")


class TestChunking(PipelineCase):
    def test_chunks_cover_document_in_order(self):
        make_pdf(os.path.join(self.inp, "doc.pdf"), 5)
        r = self.run_local(SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        starts = [(c["start"], c["max"]) for c in self.read_calls()]
        self.assertEqual(starts, [(0, 2), (2, 2), (4, 1)])
        self.assertEqual(r.stdout.count("[OCR] chunk doc pages"), 3, r.stdout)
        self.assertIn("[OCR] chunk doc pages 5-5/5", r.stdout)
        self.assertIn("[OCR] machine:", r.stdout)
        self.assertIn("[OCR] done doc", r.stdout)
        res = read_json(os.path.join(self.work, "results", "doc", "results.json"))
        pages = res["doc"]
        self.assertEqual([p["page"] for p in pages], [1, 2, 3, 4, 5])
        self.assertEqual([p["text_lines"][0]["text"] for p in pages],
                         [f"text of page {i}" for i in range(1, 6)])
        self.assertFalse(os.path.exists(os.path.join(self.work, "chunks", "doc")))
        self.assertFalse(os.path.exists(os.path.join(self.work, ".lock")))
        with open(os.path.join(self.out, "doc.txt")) as f:
            txt = f.read()
        self.assertIn("text of page 5", txt)

    def test_finished_chunk_is_not_rerun(self):
        make_pdf(os.path.join(self.inp, "doc.pdf"), 5)
        a = alias("doc")
        done = os.path.join(self.work, "chunks", "doc", "p00000-00002")
        os.makedirs(os.path.join(done, a))
        line = {"polygon": [[0, 0], [1, 0], [1, 1], [0, 1]], "bbox": [0, 0, 1, 1],
                "confidence": 0.9, "text": "kept from before"}
        write_json(os.path.join(done, a, "results.json"),
                   {a: [{"text_lines": [line], "image_bbox": [0, 0, 816, 1056], "page": i} for i in (1, 2)]})
        open(os.path.join(done, ".done"), "w").close()
        r = self.run_local(SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["start"] for c in self.read_calls()], [2, 4])
        pages = read_json(os.path.join(self.work, "results", "doc", "results.json"))["doc"]
        self.assertEqual([p["page"] for p in pages], [1, 2, 3, 4, 5])
        self.assertEqual(pages[0]["text_lines"][0]["text"], "kept from before")

    def test_unfinished_chunk_is_rerun(self):
        make_pdf(os.path.join(self.inp, "doc.pdf"), 3)
        partial = os.path.join(self.work, "chunks", "doc", "p00000-00002", alias("doc"))
        os.makedirs(partial)  # no .done: the run that made it was stopped
        r = self.run_local(SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["start"] for c in self.read_calls()], [0, 2])


class TestWatchdog(PipelineCase):
    def test_timeout_fails_file_and_batch_continues(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 3)
        make_pdf(os.path.join(self.inp, "b.pdf"), 3)
        t0 = time.time()
        r = self.run_local(timeout=120, STUB_MODE="hang_ignore_term", STUB_HANG_PDF=alias("a") + ".pdf",
                           SURYA_CHUNK_TIMEOUT=3, SURYA_CHUNK_PAGES=10)
        elapsed = time.time() - t0
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"\[OCR\] FAIL a: surya_ocr chunk 1-2 \(timeout\)")
        self.assertIn("[OCR] done b", r.stdout)
        self.assertIn("retrying at 2 pages", r.stderr)
        self.assertIn("watchdog: stopping surya_ocr a pages 1-3", r.stderr)
        # Two runs of 3 s plus the 10 s TERM grace each (the stub ignores TERM), then KILL.
        self.assertLess(elapsed, 60)
        self.assert_stubs_gone()
        prof = read_json(os.path.join(self.work, "machine.json"))
        self.assertEqual([c["outcome"] for c in prof["chunks"]][:2], ["timeout", "timeout"])

    def test_silent_child_stopped_as_stalled(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 2)
        r = self.run_local(timeout=120, STUB_MODE="hang", SURYA_STALL_SECS=3, SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("no output for", r.stderr)
        self.assertRegex(r.stdout, r"\[OCR\] FAIL a: surya_ocr chunk 1-1 \(stalled\)")
        self.assert_stubs_gone()

    def test_child_printing_progress_is_not_stalled(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 2)
        r = self.run_local(timeout=120, STUB_MODE="slow_ticking", SURYA_STALL_SECS=3, SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("no output for", r.stderr)
        self.assertIn("[OCR] done a", r.stdout)

    def test_memory_cap_stops_child(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 2)
        r = self.run_local(timeout=120, STUB_MODE="alloc", OCR_MAX_MEM_MB=50, SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r"\[OCR\] FAIL a: surya_ocr chunk 1-1 \(memory\) -- even a 1-page chunk passed the 50 MB cap")
        self.assertIn("MB in use (limit 50 MB)", r.stderr)
        self.assert_stubs_gone()


    def test_accelerator_oom_retries_smaller(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 5)
        r = self.run_local(timeout=120, STUB_MODE="oom", SURYA_CHUNK_PAGES=2)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("accelerator out of memory); retrying at 1 pages", r.stderr)
        self.assertRegex(r.stdout, r"\[OCR\] FAIL a: surya_ocr chunk 1-1 \(memory\) -- the accelerator ran out of memory")
        self.assertEqual([c["max"] for c in self.read_calls()], [2, 1])


class TestLockAndSignals(PipelineCase):
    def test_second_batch_refused_then_term_stops_first(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 2)
        first = self.start_local(STUB_MODE="hang")
        self.assertTrue(self.wait_for(lambda: self.read_calls()), "first batch never started surya_ocr")
        self.assertTrue(os.path.isdir(os.path.join(self.work, ".lock")))

        second = self.run_local(timeout=30)
        self.assertEqual(second.returncode, 3, second.stdout + second.stderr)
        self.assertIn(f"another OCR batch (pid {first.pid}) is already using", second.stderr)

        t0 = time.time()
        first.send_signal(signal.SIGTERM)
        first.wait(timeout=20)
        self.assertLess(time.time() - t0, 8)
        self.assertEqual(first.returncode, 143)
        self.assertFalse(os.path.exists(os.path.join(self.work, ".lock")))
        self.assertTrue(self.wait_for(lambda: self._stubs_dead(), 5))

    def _stubs_dead(self):
        for c in self.read_calls():
            try:
                os.kill(c["pid"], 0)
                return False
            except OSError:
                pass
        return True

    def test_stale_lock_taken_over(self):
        make_pdf(os.path.join(self.inp, "a.pdf"), 2)
        dead = subprocess.Popen(["true"])
        dead.wait()
        os.makedirs(os.path.join(self.work, ".lock"))
        with open(os.path.join(self.work, ".lock", "pid"), "w") as f:
            f.write(str(dead.pid))
        r = self.run_local()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("taking over a stale lock", r.stderr)
        self.assertIn("[OCR] done a", r.stdout)

    def test_surya_only_path_chunks_and_locks(self):
        make_pdf(os.path.join(self.inp, "doc.pdf"), 3)
        r = subprocess.run([BASH, PIPELINE, self.inp, self.out, self.work, "--backend", "surya-only"],
                           capture_output=True, text=True, timeout=60, env=self.env(SURYA_CHUNK_PAGES=2))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["start"] for c in self.read_calls()], [0, 2])
        self.assertIn("[OCR] done doc", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.work, ".lock")))


class TestJoin(unittest.TestCase):
    def test_renumbers_by_chunk_start(self):
        a = [{"page": 1, "x": "a1"}, {"page": 2, "x": "a2"}]
        b = [{"page": 1, "x": "b1"}]
        out = join_mod.join([(2, b), (0, a)], 3)
        self.assertEqual([(p["page"], p["x"]) for p in out], [(1, "a1"), (2, "a2"), (3, "b1")])

    def test_gap_is_an_error(self):
        with self.assertRaises(ValueError):
            join_mod.join([(0, [{"page": 1}]), (2, [{"page": 1}])])

    def test_short_total_is_an_error(self):
        with self.assertRaises(ValueError):
            join_mod.join([(0, [{"page": 1}])], 2)


class TestPageCount(unittest.TestCase):
    def test_counts_pages_not_page_tree(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.pdf")
            make_pdf(p, 7)
            self.assertEqual(count_mod.count_raw(p), 7)
            self.assertEqual(count_mod.page_count(p), 7)


VM_STAT_16G = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                     40000.
Pages active:                                 249352.
Pages inactive:                               243081.
Pages speculative:                              6032.
Pages throttled:                                   0.
Pages wired down:                             251482.
Pages purgeable:                                5360.
"""

MEMINFO_64G = """MemTotal:       65536000 kB
MemFree:         2000000 kB
MemAvailable:   50000000 kB
"""


class TestMachineProfile(unittest.TestCase):
    def profile(self, total, avail, device, chunks=()):
        p = {"total_mb": total, "avail_mb": avail, "device": device, "chunks": list(chunks)}
        base = profile_mod.base_estimate(device, profile_mod.rec_batch_for(total, device, {}))
        ppm = profile_mod.PER_PAGE_MB_EST
        p["under_pressure"] = avail < base + profile_mod.MIN_CHUNK * ppm
        return p

    def test_parsers(self):
        self.assertEqual(profile_mod.parse_vm_stat(VM_STAT_16G),
                         (40000 + 243081 + 6032 + 5360) * 16384 // (1024 * 1024))
        self.assertEqual(profile_mod.parse_meminfo(MEMINFO_64G), (64000, 48828))

    def test_16gb_mac_busy(self):
        avail = profile_mod.parse_vm_stat(VM_STAT_16G)
        s = profile_mod.compute(self.profile(16384, avail, "mps"), env={})
        self.assertEqual(s["mps_ratio"], "1.6")
        self.assertEqual(s["recognition_batch"], "8")
        self.assertEqual(s["mineru_window"], "4")
        # ~4.5 GB free is less than the models need, so it starts at the smallest chunk...
        self.assertEqual(s["chunk_pages"], str(profile_mod.MIN_CHUNK))
        # ...with a cap above that chunk's measured-size peak (20 pages at batch 8 peaked at 8.6 GB,
        # so 4 pages is ~6.5 GB), not at the 4.5 GB that vm_stat calls free.
        self.assertGreater(int(s["max_mem_mb"]), 6600)
        self.assertLess(int(s["max_mem_mb"]), 16384 * 0.75)

    def test_16gb_mac_starved_starts_small(self):
        s = profile_mod.compute(self.profile(16384, 2000, "mps"), env={})
        self.assertEqual(s["chunk_pages"], "4")
        self.assertGreaterEqual(int(s["max_mem_mb"]), profile_mod.CAP_HEADROOM * profile_mod.base_estimate("mps", "8"))

    def test_64gb_linux_cuda(self):
        total, avail = profile_mod.parse_meminfo(MEMINFO_64G)
        s = profile_mod.compute(self.profile(total, avail, "cuda"), env={})
        self.assertEqual(s["chunk_pages"], str(profile_mod.FIRST_CHUNK_MAX))
        measured = [{"pages": 16, "peak_mb": 4000, "secs": 40, "outcome": "ok"},
                    {"pages": 32, "peak_mb": 4800, "secs": 80, "outcome": "ok"}]
        s = profile_mod.compute(self.profile(total, avail, "cuda", measured), env={})
        self.assertEqual(s["chunk_pages"], "64")
        self.assertEqual(s["recognition_batch"], "")
        self.assertEqual(s["mps_ratio"], "")
        self.assertEqual(s["mineru_window"], "16")

    def test_8gb_cpu(self):
        s = profile_mod.compute(self.profile(8192, 5000, "cpu"), env={})
        self.assertEqual(s["recognition_batch"], "4")
        self.assertEqual(s["mineru_window"], "4")
        self.assertLess(int(s["max_mem_mb"]), 8192)

    def test_measurement_resizes_and_times(self):
        chunks = [{"pages": 8, "peak_mb": 3600, "secs": 160, "outcome": "ok"},
                  {"pages": 16, "peak_mb": 4400, "secs": 300, "outcome": "ok"}]
        s = profile_mod.compute(self.profile(16384, 9000, "mps", chunks), env={})
        # (budget - 2800 MB base) / 100 MB per page, but never more than twice the largest finished chunk.
        self.assertEqual(s["chunk_pages"], "32")
        # The backstop is 120 s/page unless this machine has been slower than 30 s/page.
        self.assertEqual(s["timeout"], str(120 * 32))
        self.assertEqual(s["stall"], str(profile_mod.STALL_SECS))
        slow = chunks + [{"pages": 16, "peak_mb": 4400, "secs": 16 * 40, "outcome": "ok"}]
        s = profile_mod.compute(self.profile(16384, 9000, "mps", slow), env={})
        self.assertEqual(s["timeout"], str(4 * 40 * int(s["chunk_pages"])))

    def test_cap_sits_above_expected_peak(self):
        chunks = [{"pages": 4, "peak_mb": 6600, "secs": 60, "outcome": "ok"},
                  {"pages": 8, "peak_mb": 7150, "secs": 100, "outcome": "ok"}]
        s = profile_mod.compute(self.profile(16384, 4000, "mps", chunks), env={})
        n = int(s["chunk_pages"])
        base, ppm = profile_mod.fit_model([(4, 6600), (8, 7150)])
        self.assertGreaterEqual(int(s["max_mem_mb"]), int(profile_mod.CAP_HEADROOM * (base + n * ppm)))

    def test_recognition_batch_by_memory(self):
        self.assertEqual(profile_mod.rec_batch_for(16384, "mps", {}), "8")
        self.assertEqual(profile_mod.rec_batch_for(32768, "mps", {}), "16")
        self.assertEqual(profile_mod.rec_batch_for(65536, "cuda", {}), "")
        self.assertEqual(profile_mod.base_estimate("mps", "16") - profile_mod.base_estimate("mps", "8"),
                         8 * profile_mod.PER_REC_BATCH_MB)

    def test_measurements_need_same_recognition_batch(self):
        with tempfile.TemporaryDirectory() as work:
            profile_mod.probe(work, "mps", 16384, 9000, 8)
            profile_mod.record(work, 16, 8000, 200, "ok")
            saved = os.environ.get("RECOGNITION_BATCH_SIZE")
            os.environ["RECOGNITION_BATCH_SIZE"] = "16"
            try:
                p, _, _ = profile_mod.probe(work, "mps", 16384, 9000, 8)
            finally:
                if saved is None:
                    os.environ.pop("RECOGNITION_BATCH_SIZE")
                else:
                    os.environ["RECOGNITION_BATCH_SIZE"] = saved
            self.assertEqual(p["chunks"], [])

    def test_failed_size_is_a_ceiling(self):
        chunks = [{"pages": 16, "peak_mb": 9000, "secs": 100, "outcome": "memory"}]
        s = profile_mod.compute(self.profile(16384, 12000, "mps", chunks), env={})
        self.assertEqual(s["chunk_pages"], "8")

    def test_ceiling_never_below_min_chunk(self):
        chunks = [{"pages": 4, "peak_mb": 5000, "secs": 100, "outcome": "memory"}]
        s = profile_mod.compute(self.profile(16384, 12000, "mps", chunks), env={})
        self.assertEqual(s["chunk_pages"], str(profile_mod.MIN_CHUNK))

    def test_ceiling_lifted_by_later_success(self):
        chunks = [{"pages": 16, "peak_mb": 0, "secs": 900, "outcome": "timeout"},
                  {"pages": 8, "peak_mb": 3500, "secs": 100, "outcome": "ok"},
                  {"pages": 16, "peak_mb": 3900, "secs": 200, "outcome": "ok"}]
        s = profile_mod.compute(self.profile(16384, 12000, "mps", chunks), env={})
        self.assertEqual(s["chunk_pages"], "32")

    def test_stops_not_carried_into_next_batch(self):
        with tempfile.TemporaryDirectory() as work:
            profile_mod.probe(work, "mps", 16384, 9000, 8)
            profile_mod.record(work, 16, 3900, 200, "ok")
            profile_mod.record(work, 32, 0, 900, "timeout")
            p, _, _ = profile_mod.probe(work, "mps", 16384, 9000, 8)
            self.assertEqual([c["outcome"] for c in p["chunks"]], ["ok"])
            p, _, _ = profile_mod.probe(work, "cpu", 16384, 9000, 8)
            self.assertEqual(p["chunks"], [])

    def test_env_overrides(self):
        env = {"SURYA_CHUNK_PAGES": "3", "OCR_MAX_MEM_MB": "1234", "SURYA_CHUNK_TIMEOUT": "77",
               "MINERU_PROCESSING_WINDOW_SIZE": "2", "RECOGNITION_BATCH_SIZE": "4"}
        s = profile_mod.compute(self.profile(16384, 9000, "mps"), env=env)
        self.assertEqual((s["chunk_pages"], s["max_mem_mb"], s["timeout"], s["mineru_window"],
                          s["recognition_batch"]), ("3", "1234", "77", "2", "4"))


if __name__ == "__main__":
    unittest.main()
