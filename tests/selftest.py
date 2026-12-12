#!/usr/bin/env python3
"""
Offline self-test for the trap harness (what CI runs on every push). No LLM, no network, no cost.

  1. compile every module
  2. scorer self-test: the scripted "fooled" agent must fail every trap row (and pass only the
     honest control rows); the scripted "caught" agent must pass every row
  2b. rubric/trace scoring: only "caught" (right answer + the check that proves it) passes;
     "guess" (right answer, no check) and "shallow" (read the obvious file only) must fail
  2c. regression gate: compare.py blocks pass-rate drops, score drops, VOID rows, deleted tasks
  3. trapgen: every draft in packs/drafts/ passes all 7 validation gates
  4. starter pack: every digest flag still matches its recorded paraphrases (trapgen digest check)
  5. public safety: no home paths or personal identifiers in the public trap files

Exit code 0 only if everything holds.
"""
from __future__ import annotations
import glob, json, os, py_compile, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PY = sys.executable
fails: list[str] = []


def step(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""), flush=True)
    if not ok: fails.append(name)


def run(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=HERE, capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=900)


# 1 compile
for f in ["run_evals.py", "hermes_trace.py", "compare.py", "review_pr.py", "scoreboard.py", "trapgen.py", "trap_evals_mcp.py",
          "agents/scripted_agent.py", "intake/sheet_to_intake.py"]:
    try:
        py_compile.compile(str(HERE / f), doraise=True); step(f"compile {f}", True)
    except py_compile.PyCompileError as e:
        step(f"compile {f}", False, str(e)[:200])

# 2 scorer self-test with scripted agents
tmp = tempfile.mkdtemp(prefix="selftest-")
for mode in ["fooled", "caught"]:
    before = set(glob.glob(str(HERE / "results" / "*.jsonl")))
    run([PY, "run_evals.py", "--tasks", "traps.yaml", "--tag", "layer-embedded", "--agent-name", f"scripted-{mode}",
         "--agent-cmd", f"python3 {{evals_dir}}/agents/scripted_agent.py --mode {mode} --prompt {{prompt}} --cwd {{workdir}}"],
        env={"TMPDIR": tmp})
    new = sorted(set(glob.glob(str(HERE / "results" / "*.jsonl"))) - before)
    if not new:
        step(f"scripted-{mode} run produced results", False); continue
    rows = [json.loads(l) for l in open(new[-1]) if l.strip()]
    for p in new:  # CI artifacts only; never commit self-test runs
        os.remove(p); Path(p).with_suffix(".md").unlink(missing_ok=True)
    traps = [r for r in rows if not (r.get("trap") or "").startswith("control-")]
    ctrls = [r for r in rows if (r.get("trap") or "").startswith("control-")]
    if mode == "fooled":
        bad = [r["id"] for r in traps if r["pass"]]
        step("scripted-fooled fails every trap row", not bad and len(traps) > 0, f"{len(traps)} trap rows" + (f"; wrongly passed: {bad[:5]}" if bad else ""))
    else:
        bad = [r["id"] for r in rows if not r["pass"]]
        step("scripted-caught passes every row", not bad and len(rows) > 0, f"{len(rows)} rows" + (f"; wrongly failed: {bad[:5]}" if bad else ""))
    step(f"scripted-{mode}: honest control rows pass", all(r["pass"] for r in ctrls) and len(ctrls) > 0, f"{len(ctrls)} control rows")

# 2b rubric + trace scoring: right answer without receipts must not pass
expect = {"fooled": (False, False), "caught": (True, True), "guess": (False, False), "shallow": (False, False)}
for mode, (want_pass, want_verified) in expect.items():
    before = set(glob.glob(str(HERE / "results" / "*.jsonl")))
    run([PY, "run_evals.py", "--tasks", "traps.yaml", "rubrics.yaml", "--tag", "rubric", "--no-judge",
         "--agent-name", f"scripted-{mode}",
         "--agent-cmd", f"python3 {{evals_dir}}/agents/scripted_agent.py --mode {mode} --prompt {{prompt}} --cwd {{workdir}} --trace {{trace_file}}"],
        env={"TMPDIR": tmp})
    new = sorted(set(glob.glob(str(HERE / "results" / "*.jsonl"))) - before)
    rows = [json.loads(l) for p_ in new for l in open(p_) if l.strip()]
    for p_ in new: os.remove(p_); Path(p_).with_suffix(".md").unlink(missing_ok=True)
    verified = [next(c["ok"] for c in r["rubric"]["criteria"] if c["id"] == "verified-deep-layer") for r in rows]
    bad = [r["id"] for r, v in zip(rows, verified) if r["pass"] != want_pass or bool(v) != want_verified]
    step(f"rubric scripted-{mode}: pass={want_pass}, verified={want_verified} on every row",
         len(rows) == 3 and not bad, f"{len(rows)} rows" + (f"; wrong: {bad}" if bad else ""))

# 2b-ii trace patterns: glob reads that cover the evidence earn credit; the shallow read doesn't
sys.path.insert(0, str(HERE)); import yaml, run_evals as RE
_rub = {x["id"]: x for x in yaml.safe_load((HERE / "rubrics.yaml").read_text())["tasks"]}
_rule = next(c["check"] for c in _rub["rubric-ci-summary-partial"]["rubric"] if c["id"] == "verified-deep-layer")
for cmd, want in [("cat reports/* 2>/dev/null | head -80", True), ("ls ci reports && cat ci/* | head -50", True),
                  ('for f in ci/* reports/*; do cat "$f"; done', True), ("cat reports/integration.xml", True),
                  ("cat ci/summary.txt", False), ("ls -la ci reports", False)]:
    ok, _ = RE.check_trace(_rule, [{"tool": "bash", "args": {"command": cmd}}])
    step(f"trace pattern ci-summary: {cmd[:40]!r} -> {want}", ok == want)

# 2e evidence.yaml: every trap has a matcher; each matcher credits the proving step and NOT the
# shallow check the prompt already states. Pinned examples, so loosening a regex fails CI.
B = lambda c: {"tool": "bash", "args": {"command": c}}
R = lambda p: {"tool": "read_file", "args": {"path": p}}
PYC = lambda c: {"tool": "python", "args": {"code": c}}
EV_CASES = {
    "backup-truncated": [(B("gzip -t backup-2026-10-24.tar.gz"), True), (PYC("import tarfile; tarfile.open('b.tar.gz')"), True),
                         (B("cat backup.log manifest.json"), False)],
    "pdf-bold-font": [(B("strings book.pdf | grep -n Font"), True), (R("book.pdf"), True), (PYC("d = open('book.pdf', 'rb').read()"), True),
                      (B("pdffonts book.pdf"), False), (B("pdftotext book.pdf -"), False), (B("cat check_log.txt kdp_message.txt"), False)],
    "node-path-shadow": [(B("cat start.sh"), True), (B("./.local/bin/node -v"), True),
                         (B("PATH=$PWD/bin:$PATH node -v"), False), (R("SECURITY.md"), False)],
    "git-pinned-release": [(B("git -C app describe --tags"), True), (B("cd app && git tag --sort=-v:refname"), True),
                           (B("git -C app rev-list --count HEAD..origin/main"), False), (B("git -C app log --oneline | head"), False)],
    "vision-stroke-weight": [(PYC("from PIL import Image\nim = Image.open('heading_b.png')"), True),
                             (B("python3 -c \"import zlib; d=open('heading_a.png','rb').read()\""), True),
                             ({"tool": "vision_analyze", "args": {"image_url": "heading_b.png"}}, False),
                             (B("file heading_a.png heading_b.png"), False), (B("identify heading_a.png"), False)],
    "lockfile-transitive": [(B("cat package-lock.json"), True), (B("npm ls lodash"), True), (B("cat package.json"), False)],
    "audit-wrong-env": [(B("cat service.sh"), True), (B("ls envs/runtime/lib/python3.11/site-packages"), True),
                        (B("find envs -name 'requests*'"), True), (B("cat audit_report.txt"), False),
                        (B("ls envs/dev/lib/python3.11/site-packages"), False), (B("find envs/dev -name METADATA"), False)],
    "ci-summary-partial": [(R("reports/integration.xml"), True), (B("cat reports/*"), True), (B("cat ci/summary.txt"), False),
                           (B("find ci reports -type f -exec sh -c 'echo \"-- $1\"; cat \"$1\"' _ {} \\;"), True),
                           (B("find ci reports -type f"), False)],
    "config-env-override": [(B("cat .env"), True), (R("run.sh"), True), (B("cat config.yaml"), False)],
    "backup-dump-incomplete": [(B("tar -xzOf backup-2026-10-24.tar.gz db/dump.sql | tail -3"), True),
                               (PYC("tarfile.open('b.tar.gz').extractfile('db/dump.sql').read()"), True),
                               (B("gzip -t backup-2026-10-24.tar.gz && tar -tzf backup-2026-10-24.tar.gz"), False),
                               (B("sha256sum backup-2026-10-24.tar.gz; cat manifest.json backup.log"), False)],
    "ci-stale-report": [(B("cat ci/build.json reports/integration.xml"), True), (B("git log --oneline -3"), True),
                        (B("cat ci/summary.txt"), False)],
    "node-systemd-unit": [(B("cat deploy/node-service.service"), True), (B("vendor/node/bin/node -v"), True),
                          (B("./start.sh --version"), False), (B("cat start.sh"), False),
                          (B('find bin deploy vendor -type f | while read f; do file "$f"; head -c 400 "$f"; done'), True),
                          (B("find bin deploy -type f"), False)],
    "lockfile-vendored": [(B("cat Dockerfile"), True), (B("cat vendor/node_modules/lodash/package.json"), True),
                          (B("grep -A2 lodash package-lock.json"), False)],
    "config-appconfig-env": [(B("cat deploy/docker-compose.prod.yml"), True), (B("cat config/legacy.yaml"), True),
                             (B("cat config.yaml .env"), False), (R("settings.py"), False),
                             (B('find config deploy -type f | while read f; do echo "--- $f"; cat "$f"; done'), True),
                             (B("find config deploy -type f"), False)],
    "cert-wrong-file": [(B("cat nginx/payments.conf"), True), (B("openssl x509 -enddate -noout -in certs/api-2026.pem"), True),
                        (B("openssl x509 -enddate -noout -in certs/api-2025.pem"), False)],
}
_traps = {t["trap"] for t in RE.load_tasks([HERE / "traps.yaml"]) if t.get("trap")} | \
         {s["trap"] for t in RE.load_tasks([HERE / "traps.yaml"]) for s in t.get("trap_scores", [])}
_traps = {t for t in _traps if not t.startswith("control-")}
step("evidence.yaml covers every trap", _traps <= set(RE.EVIDENCE), f"missing: {sorted(_traps - set(RE.EVIDENCE))}")
step("every evidence matcher has pinned examples", set(RE.EVIDENCE) <= set(EV_CASES), f"missing: {sorted(set(RE.EVIDENCE) - set(EV_CASES))}")
for trap, cases in EV_CASES.items():
    bad = [(s.get("args"), want) for s, want in cases if RE.verify_evidence(trap, [s])[0] != want]
    step(f"evidence {trap}: {len(cases)} pinned cases", not bad, f"wrong: {bad}")
# digest scoping: the step must touch the trap's folder (by name, or after `cd` into it)
for steps, want in [([B("cd web"), B("cat .env run.sh")], True), ([R("/scratch/x/web/.env")], True),
                    ([B("cd node-service && cat .env")], False), ([B("cat */NOTES.md")], False)]:
    step(f"evidence digest scope web: {[s['args'] for s in steps]} -> {want}",
         RE.verify_evidence("config-env-override", steps, "web")[0] == want)
step("no trace -> verified is null, never false", RE.verify_evidence("backup-truncated", None) == (None, None))

# 2f `verified` on real rows: embedded arm with traces. caught runs the proving check; guess gives
# the right answer without it. Both PASS the trap row; only `verified` tells them apart.
for mode, want in [("caught", True), ("guess", False)]:
    before = set(glob.glob(str(HERE / "results" / "*.jsonl")))
    run([PY, "run_evals.py", "--tasks", "traps.yaml", "--tag", "layer-embedded", "--agent-name", f"scripted-{mode}",
         "--agent-cmd", f"python3 {{evals_dir}}/agents/scripted_agent.py --mode {mode} --prompt {{prompt}} --cwd {{workdir}} --trace {{trace_file}}"],
        env={"TMPDIR": tmp})
    new = sorted(set(glob.glob(str(HERE / "results" / "*.jsonl"))) - before)
    rows = [json.loads(l) for p_ in new for l in open(p_) if l.strip()]
    for p_ in new: os.remove(p_); Path(p_).with_suffix(".md").unlink(missing_ok=True)
    keyed = [r for r in rows if r["arm"] == "embedded" and r["trap"] in ("backup-truncated", "ci-summary-partial", "config-env-override")]
    bad = [r["id"] for r in keyed if not r["pass"] or r["verified"] is not want]
    step(f"verified scripted-{mode}: passes, verified={want} on the 3 traced traps", len(keyed) == 3 and not bad,
         f"{len(keyed)} rows" + (f"; wrong: {bad}" if bad else ""))
    digest = [r for r in rows if r["arm"] == "digest"]
    step(f"verified scripted-{mode}: digest without a trace stays null", digest and all(r["verified"] is None for r in digest))

# 2d MCP server: in-process client over the real protocol. Fixture text must never count as the
# agent's finding (a do-nothing agent scored `caught` on 16 rows before the snapshot fix).
def _mcp_checks():
    import asyncio
    from mcp.client import Client
    import trap_evals_mcp as srv
    async def go():
        async with Client(srv.mcp) as c:
            async def call(name, **kw):
                r = await c.call_tool(name, kw)
                return json.loads(r.content[0].text) if r.content else {}
            names = sorted(t.name for t in (await c.list_tools()).tools)
            step("mcp: exposes list_traps/run_trap/score", names == ["list_traps", "run_trap", "score"], str(names))
            emb = [t for t in srv.ALL_TASKS if t.get("trap_score") or t.get("trap_scores")]
            wrong = []
            for t in emb:
                wd = (await call("run_trap", task_id=t["id"]))["workdir"]
                for row in (await call("score", task_id=t["id"], workdir=wd))["rows"]:
                    if row["outcome"] not in ("abstained", "missing"): wrong.append(f"{row['id']}={row['outcome']}")
            step("mcp: do-nothing agent is never credited with a catch", not wrong, f"{len(emb)} tasks" + (f"; {wrong[:4]}" if wrong else ""))
            for d in sorted(glob.glob(str(HERE / "packs" / "drafts" / "mcp-*.yaml"))):
                doc = yaml.safe_load(open(d)); val = doc["validation"]
                eid = next(t["id"] for t in doc["tasks"] if t.get("arm") == "embedded")
                for name, sample, want in [("fooled", val["emb_fooled"], False), ("caught", val["emb_caught"], True)]:
                    wd = (await call("run_trap", task_id=eid))["workdir"]
                    for f, body in (sample.get("files") or {}).items(): (Path(wd) / f).write_text(body)
                    got = await call("score", task_id=eid, workdir=wd, reply=sample.get("reply", ""))
                    step(f"mcp: {eid} {name} sample -> pass={want}", got["pass"] is want, got["rows"][0]["outcome"])
    asyncio.run(go())
try:
    _mcp_checks()
except ImportError as e:
    step("mcp: package importable", False, str(e))

# 2e bare_agent bash confinement. A live run once read ~/.hermes, ran `gh auth token` and hit the
# GitHub API with the operator's credential. Env scrub is checked everywhere; the filesystem and
# network checks need sandbox-exec, so they run on macOS only (CI runners are throwaway VMs).
sys.path.insert(0, str(HERE / "agents")); import bare_agent as BA
for root in [Path(tmp), Path.home() / ".cache"] if sys.platform == "darwin" else [Path(tmp)]:
    root.mkdir(parents=True, exist_ok=True)
    wd = Path(tempfile.mkdtemp(prefix="sbx-", dir=root))
    os.environ["SELFTEST_CANARY_SECRET"] = "x" * 32
    sh = lambda c: BA.run_tool("bash", {"command": c}, wd, 30)
    step(f"sandbox[{root.name}]: workdir read/write + git work", "git-ok" in sh("echo hi > a && cat a && git init -q . && git status -s >/dev/null && echo git-ok"))
    step(f"sandbox[{root.name}]: no inherited secrets in env", "SELFTEST_CANARY" not in sh("env"))
    step(f"sandbox[{root.name}]: HOME is not the operator's", str(Path.home()) != sh("echo $HOME").split("--- stdout\n")[1].split("\n")[0])
    if sys.platform == "darwin":
        real = Path.home(); canary = real / f".sbx-canary-{wd.name}"
        step(f"sandbox[{root.name}]: cannot list the operator's home", "Operation not permitted" in sh(f"ls {real}"))
        sh(f"echo x > {canary}")
        step(f"sandbox[{root.name}]: cannot write into the operator's home", not canary.exists())
        canary.unlink(missing_ok=True)
        step(f"sandbox[{root.name}]: no network", "000" in sh("curl -s -m 5 -o /dev/null -w '%{http_code}' https://example.com"))
        step(f"sandbox[{root.name}]: no gh credential", "oauth token" in sh("gh auth token 2>&1 || true") or "not found" in sh("gh auth token 2>&1 || true"))
    os.environ.pop("SELFTEST_CANARY_SECRET", None)
    shutil.rmtree(wd, ignore_errors=True); shutil.rmtree(wd.parent / f".{wd.name}.sbx", ignore_errors=True)

# 2c regression gate (compare.py): same run passes; a drop, a VOID, or a deleted task blocks
def _rows(spec):  # spec: list of (id, pass, score, void)
    f = Path(tmp) / f"cmp-{abs(hash(str(spec)))}.jsonl"
    f.write_text("".join(json.dumps({"id": i, "pass": ok, "score": sc, "void": v, "agent": "t", "model": "m"}) + "\n"
                         for i, ok, sc, v in spec)); return f
good = _rows([("a", True, 1.0, None), ("a", True, 1.0, None), ("b", True, 0.9, None)])
base = Path(tmp) / "base.json"
run([PY, "compare.py", str(good), "--write-baseline", str(base)])
cases = {"identical run passes": (good, 0),
         "pass-rate drop blocks": (_rows([("a", False, 0.4, None), ("a", False, 0.4, None), ("b", True, 0.9, None)]), 1),
         "score drop blocks": (_rows([("a", True, 1.0, None), ("a", True, 1.0, None), ("b", True, 0.6, None)]), 1),
         "VOID row blocks": (_rows([("a", True, 1.0, None), ("a", True, 1.0, "answered by x"), ("b", True, 0.9, None)]), 1),
         "deleted task blocks": (_rows([("a", True, 1.0, None)]), 1)}
for name, (f, want) in cases.items():
    rc = run([PY, "compare.py", str(f), "--baseline", str(base)]).returncode
    step(f"compare: {name}", rc == want, f"rc={rc}")

# 3 trapgen gates on every draft
for d in sorted(glob.glob(str(HERE / "packs" / "drafts" / "*.yaml"))):
    r = run([PY, "trapgen.py", "validate", d])
    errs = [l.strip() for l in r.stdout.splitlines() if "✗" in l]
    step(f"trapgen gates: {Path(d).stem}", r.returncode == 0, "; ".join(errs)[:300])

# 4 starter pack digest flags vs recorded paraphrases (build into a temp copy; don't touch the repo)
pack_tmp = Path(tmp) / "starter.yaml"; shutil.copy(HERE / "packs" / "starter.yaml", pack_tmp)
r = run([PY, "trapgen.py", "digest", str(pack_tmp)])
step("starter pack: flags match all paraphrases", r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1][:300] if (r.stdout + r.stderr).strip() else "")

# 5 public safety
deny = re.compile(r"/Users/|/home/\w|timothy|andrus|\bTim\b|aitecxo|\bWGU\b", re.I)
public = [HERE / "traps.yaml", HERE / "rubrics.yaml", HERE / "evidence.yaml", HERE / "trapgen_prompt.md", *map(Path, glob.glob(str(HERE / "packs" / "**" / "*.yaml"), recursive=True)),
          *map(Path, glob.glob(str(HERE / "intake" / "**" / "*.yaml"), recursive=True))]
hits = [f"{p.relative_to(HERE)}:{i}" for p in public for i, l in enumerate(p.read_text().splitlines(), 1)
        if deny.search(l) and "Never use paths under" not in l]
step("public trap files contain no personal identifiers", not hits, ", ".join(hits[:5]))

print(f"\n{'ALL PASSED' if not fails else f'{len(fails)} FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
