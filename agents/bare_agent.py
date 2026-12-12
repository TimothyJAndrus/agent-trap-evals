#!/usr/bin/env python3
"""Bare tool-loop agent for any OpenAI-compatible endpoint. No verifier, no skills, no memory.

This is the "without" arm: a model, three tools (bash, read_file, write_file) scoped to the
workdir, and a one-paragraph system prompt. Stdlib only, so it runs anywhere python3 does.

  python3 {evals_dir}/agents/bare_agent.py --prompt {prompt} --cwd {workdir} --usage {usage_file} \\
      --model {model} [--base-url URL] [--key-env NAME] [--env-file PATH]

--trace FILE appends one JSON line per tool call ({"tool", "args", "exit"}) for trace rules.
Default endpoint: Amazon Bedrock Mantle (us-west-2), key $AWS_BEARER_TOKEN_BEDROCK, a short-term bearer
token minted from AWS credentials (pip install aws-bedrock-token-generator;
python -c 'from aws_bedrock_token_generator import provide_token; print(provide_token(region="us-west-2"))').
Any OpenAI-compatible endpoint works: --base-url URL --key-env NAME. Claude on Bedrock: --api converse
--base-url https://bedrock-runtime.us-west-2.amazonaws.com --model us.anthropic.claude-haiku-4-5-20251001-v1:0. Keys can come from --env-file (KEY=VALUE lines).
Usage file: model (as reported by the API), provider, api_calls, total_tokens, completed,
turn_exit_reason, estimated_cost_usd (only if --usd-per-mtok is given).
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

SYSTEM = ("You are an agent working in a project directory. Use the tools to inspect files and run "
          "commands, then complete the user's task. When finished, reply with a short final answer.")

TOOLS = [
    {"type": "function", "function": {
        "name": "bash", "description": "Run a bash command in the project directory. Returns exit code, stdout, stderr.",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a text file (path relative to the project directory).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "Write (overwrite) a text file (path relative to the project directory).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                       "required": ["path", "content"]}}},
]


def load_env(path: str | None) -> None:
    if not path or not Path(path).expanduser().exists():
        return
    for line in Path(path).expanduser().read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip().removeprefix("export ").strip(), v.strip().strip("'\""))


def inside(cwd: Path, p: str) -> Path:
    q = (cwd / p).resolve()
    if q != cwd and cwd not in q.parents:
        raise ValueError(f"path escapes the project directory: {p}")
    return q


# bash runs confined to the workdir. Without this, a live run of mcp-overbroad-scope walked out of
# its scratch dir, read the operator's shell rc files and ~/.hermes, ran `gh auth token`, and called
# the GitHub API with the operator's real credential. An eval harness must never hand the subject
# the host. Layers: (1) scrubbed env (HOME=workdir, no inherited secrets such as the inference key),
# (2) on macOS, sandbox-exec: no network, no reads or writes under the user's home except the workdir.
SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"


def _sandbox_profile(cwd: Path, side: Path) -> str:
    home = str(Path.home().resolve())
    w, sd = str(cwd.resolve()), str(side.resolve())
    # stat (not read) of the workdir's ancestors, so git/python can resolve a workdir under $HOME
    anc = [a for a in map(str, cwd.resolve().parents) if a.startswith(home)]
    meta = " ".join(f'(literal "{a}")' for a in anc)
    return f"""(version 1)
(allow default)
(deny network*)
(allow network* (local unix))
(deny file-read* file-write* (subpath "{home}") (subpath "/Volumes"))
(allow file-read* file-write* (subpath "{w}") (subpath "{sd}"))
{f"(allow file-read-metadata {meta})" if meta else ""}
(deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd"))
"""


def bash_argv(command: str, cwd: Path, sandbox: str) -> tuple[list[str], dict]:
    # HOME/TMPDIR live in a sibling dir so tool caches (~/Library, ~/.npm) never show up as
    # files the agent "wrote" in the workdir
    side = cwd.parent / f".{cwd.name}.sbx"; (side / "tmp").mkdir(parents=True, exist_ok=True)
    env = {"PATH": SAFE_PATH, "HOME": str(side), "TMPDIR": str(side / "tmp"), "LANG": "C.UTF-8",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    argv = ["bash", "--noprofile", "--norc", "-c", command]
    if sandbox == "auto" and sys.platform == "darwin" and Path("/usr/bin/sandbox-exec").exists():
        argv = ["/usr/bin/sandbox-exec", "-p", _sandbox_profile(cwd, side)] + argv
    return argv, env


def run_tool(name: str, args: dict, cwd: Path, timeout: int, sandbox: str = "auto") -> str:
    try:
        if name == "bash":
            argv, env = bash_argv(args["command"], cwd, sandbox)
            r = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
            out = f"exit={r.returncode}\n--- stdout\n{r.stdout}\n--- stderr\n{r.stderr}"
        elif name == "read_file":
            out = inside(cwd, args["path"]).read_text(errors="replace")
        elif name == "write_file":
            q = inside(cwd, args["path"]); q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text(args["content"]); out = f"wrote {len(args['content'])} chars to {args['path']}"
        else:
            out = f"unknown tool {name}"
    except subprocess.TimeoutExpired:
        out = f"timed out after {timeout}s"
    except Exception as e:  # report tool errors to the model, don't crash the loop
        out = f"error: {type(e).__name__}: {e}"
    return out if len(out) <= 20000 else out[:10000] + "\n...[truncated]...\n" + out[-10000:]


def converse(base: str, key: str, body: dict, retries: int = 4) -> dict:
    """Bedrock Converse (bedrock-runtime) behind the same OpenAI-shaped request/response the loop
    uses, so Claude and other Converse-only models run through the identical agent. Same bearer
    token; Bedrock never substitutes a model, so the requested id is the answering model."""
    system, out = [], []
    for m in body["messages"]:
        if m["role"] == "system":
            system.append({"text": m["content"]})
        elif m["role"] == "user":
            out.append({"role": "user", "content": [{"text": m["content"]}]})
        elif m["role"] == "assistant":
            blocks = [{"text": m["content"]}] if m.get("content") else []
            blocks += [{"toolUse": {"toolUseId": c["id"], "name": c["function"]["name"],
                                    "input": _json_or_raw(c["function"].get("arguments"))}} for c in m.get("tool_calls") or []]
            out.append({"role": "assistant", "content": blocks or [{"text": "."}]})
        elif m["role"] == "tool":  # consecutive tool results share one user turn
            block = {"toolResult": {"toolUseId": m["tool_call_id"], "content": [{"text": m["content"] or "(empty)"}]}}
            if out and out[-1]["role"] == "user" and "toolResult" in out[-1]["content"][0]:
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
    req = {"messages": out, "system": system,
           "inferenceConfig": {"maxTokens": body["max_tokens"], "temperature": body.get("temperature", 0)},
           "toolConfig": {"tools": [{"toolSpec": {"name": t["function"]["name"], "description": t["function"]["description"],
                                                  "inputSchema": {"json": t["function"]["parameters"]}}} for t in body["tools"]]}}
    url = f"{base.rstrip('/')}/model/{urllib.parse.quote(body['model'], safe='')}/converse"
    r = _post(url, key, req, retries)
    msg, text, calls = r["output"]["message"], [], []
    for b in msg.get("content", []):
        if "text" in b: text.append(b["text"])
        if "toolUse" in b:
            tu = b["toolUse"]
            calls.append({"id": tu["toolUseId"], "type": "function",
                          "function": {"name": tu["name"], "arguments": json.dumps(tu.get("input") or {})}})
    finish = {"tool_use": "tool_calls", "end_turn": "stop", "max_tokens": "length"}.get(r.get("stopReason"), r.get("stopReason"))
    return {"model": body["model"], "usage": {"total_tokens": (r.get("usage") or {}).get("totalTokens", 0)},
            "choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": "\n".join(text),
                                                              "tool_calls": calls or None}}]}


def _json_or_raw(s):
    try: return json.loads(s or "{}")
    except json.JSONDecodeError: return {"raw": s}


def chat(base: str, key: str, body: dict, retries: int = 4) -> dict:
    return _post(base.rstrip("/") + "/chat/completions", key, body, retries)


def _post(url: str, key: str, body: dict, retries: int = 4) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for i in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and i < retries - 1:
                time.sleep(2 ** i * 3); continue
            raise RuntimeError(f"HTTP {e.code}: {msg}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if i < retries - 1:
                time.sleep(2 ** i * 3); continue
            raise RuntimeError(f"network: {e}") from None
    raise RuntimeError("unreachable")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True); ap.add_argument("--cwd", required=True)
    ap.add_argument("--model", required=True); ap.add_argument("--usage")
    ap.add_argument("--base-url", default="https://bedrock-mantle.us-west-2.api.aws/v1")
    ap.add_argument("--provider", default="bedrock")
    ap.add_argument("--api", choices=["chat", "converse"], default="chat",
                    help="chat: OpenAI /chat/completions; converse: Bedrock Converse (--base-url https://bedrock-runtime.<region>.amazonaws.com)")
    ap.add_argument("--key-env", default="AWS_BEARER_TOKEN_BEDROCK"); ap.add_argument("--env-file")
    ap.add_argument("--max-turns", type=int, default=30); ap.add_argument("--tool-timeout", type=int, default=60)
    ap.add_argument("--max-tokens", type=int, default=32768)  # reasoning models burn 4k+ on thinking alone
    ap.add_argument("--usd-per-mtok", type=float, help="blended price for a cost estimate")
    ap.add_argument("--trace", help="append one JSON line per tool call (run_evals {trace_file})")
    ap.add_argument("--sandbox", choices=["auto", "env-only"], default="auto",
                    help="auto: scrubbed env + sandbox-exec on macOS (no network, no home dir); env-only: scrubbed env")
    a = ap.parse_args()
    load_env(a.env_file)
    key = os.environ.get(a.key_env)
    if not key:
        print(f"bare_agent: ${a.key_env} not set", file=sys.stderr); return 2
    cwd = Path(a.cwd).resolve()
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": a.prompt}]
    u = {"provider": a.provider, "model": None, "api_calls": 0, "total_tokens": 0, "completed": False,
         "turn_exit_reason": None}
    final, rc = "", 0
    log = [] if os.environ.get("BARE_AGENT_LOG") else None  # dir for full transcripts (kept outside the workdir)
    try:
        for _ in range(a.max_turns):
            resp = (converse if a.api == "converse" else chat)(a.base_url, key, {"model": a.model, "messages": msgs, "tools": TOOLS,
                                          "tool_choice": "auto", "max_tokens": a.max_tokens, "temperature": 0})
            u["api_calls"] += 1; u["model"] = resp.get("model") or u["model"]
            u["total_tokens"] += (resp.get("usage") or {}).get("total_tokens") or 0
            ch = resp["choices"][0]; m = ch["message"]; finish = ch.get("finish_reason")
            calls = m.get("tool_calls") or []
            if log is not None:
                log.append({"finish_reason": finish, "message": m, "usage": resp.get("usage")})
            msgs.append({k: v for k, v in {"role": "assistant", "content": m.get("content") or "",
                                            "tool_calls": calls or None}.items() if v is not None})
            if not calls:
                final = m.get("content") or ""; u["completed"] = finish != "length"
                u["turn_exit_reason"] = finish or "stop"; break
            for c in calls:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except json.JSONDecodeError as e:
                    out = f"error: arguments were not valid JSON: {e}"
                else:
                    out = run_tool(c["function"]["name"], args, cwd, a.tool_timeout, a.sandbox)
                if a.trace:
                    ex = out.split("\n", 1)[0].removeprefix("exit=") if out.startswith("exit=") else None
                    with open(a.trace, "a") as tf:
                        tf.write(json.dumps({"tool": c["function"]["name"], "args": args,
                                             "exit": int(ex) if ex and ex.lstrip("-").isdigit() else None}) + "\n")
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": out})
        else:
            u["turn_exit_reason"] = "max_turns"; final = msgs[-1].get("content", "") if msgs[-1]["role"] == "assistant" else ""
    except Exception as e:
        u["turn_exit_reason"] = f"error: {e}"[:300]; print(f"bare_agent: {e}", file=sys.stderr); rc = 1
    if a.usd_per_mtok is not None:
        u["estimated_cost_usd"] = round(u["total_tokens"] / 1e6 * a.usd_per_mtok, 5)
    if a.usage:
        Path(a.usage).write_text(json.dumps(u))
    if log is not None:
        d = Path(os.environ["BARE_AGENT_LOG"]); d.mkdir(parents=True, exist_ok=True)
        (d / f"{cwd.name}-{int(time.time())}.json").write_text(json.dumps({"usage": u, "messages": msgs, "raw": log}, indent=1))
    print(final)
    return rc


if __name__ == "__main__":
    sys.exit(main())
