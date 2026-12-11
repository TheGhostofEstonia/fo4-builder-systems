"""Drive REA's MCP server over stdio, so one Ghidra import serves many queries.

usage: rea_mcp.py --list OUT.json                 write the server's tool list
       rea_mcp.py CALLS.json OUTDIR               run each {"name", "arguments"} call in order
Each call's result goes to OUTDIR/NN_<name>.json as it arrives; a failed call is recorded and the
rest still run. REA runs with the portable runtimes (see rea.sh); REA_GHIDRA_PROJECT_PATH is unset,
because REA cannot reuse an existing Ghidra project on Windows.
"""
import json, os, subprocess, sys, threading, time
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
NODE = TOOLS / "runtimes/node-v24.23.0-win-x64/node.exe"
JDK = TOOLS / "runtimes/jdk-25.0.5.1+2"
REA = TOOLS / "rea/node_modules/rea-agents/scripts/rea.mjs"


def server():
    env = dict(os.environ)
    env.pop("REA_GHIDRA_PROJECT_PATH", None)
    env.update(GHIDRA_INSTALL_DIR=str(TOOLS / "Ghidra/ghidra_12.2_PUBLIC"), JAVA_HOME=str(JDK),
               PATH=f"{JDK / 'bin'};{NODE.parent};{env['PATH']}",
               REA_GHIDRA_STARTUP_TIMEOUT_MS=env.get("REA_GHIDRA_STARTUP_TIMEOUT_MS", "3600000"),
               REA_GHIDRA_DECOMPILE_TIMEOUT_SECONDS=env.get("REA_GHIDRA_DECOMPILE_TIMEOUT_SECONDS", "300"))
    return subprocess.Popen([str(NODE), str(REA), "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env, text=True, encoding="utf-8", bufsize=1)


class Client:
    def __init__(self):
        self.proc = server()
        self.next_id = 0
        self.log = open(Path(os.environ.get("TEMP", ".")) / "rea_mcp_stderr.log", "w", encoding="utf-8")
        threading.Thread(target=lambda: [self.log.write(l) or self.log.flush() for l in self.proc.stderr], daemon=True).start()

    def send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.next_id += 1
            msg["id"] = self.next_id
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        if notify:
            return None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"REA exited ({self.proc.poll()})")
            reply = json.loads(line)
            if reply.get("id") == msg["id"]:
                return reply

    def start(self):
        self.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "rea_mcp.py", "version": "1"}})
        self.send("notifications/initialized", notify=True)


def main():
    c = Client()
    c.start()
    if sys.argv[1] == "--list":
        Path(sys.argv[2]).write_text(json.dumps(c.send("tools/list"), indent=1), encoding="utf-8")
        return
    calls = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    for i, call in enumerate(calls):
        t = time.time()
        try:
            reply = c.send("tools/call", {"name": call["name"], "arguments": call.get("arguments", {})})
        except Exception as e:  # noqa: BLE001 - record and continue
            reply = {"client_error": repr(e)}
        reply["elapsed_s"] = round(time.time() - t, 1)
        tag = call.get("tag", call["name"])
        (out / f"{i:02d}_{tag}.json").write_text(json.dumps(reply, indent=1), encoding="utf-8")
        print(f"{i:02d} {tag}: {reply['elapsed_s']} s, {'error' if 'error' in reply or reply.get('result', {}).get('isError') else 'ok'}", flush=True)
        if c.proc.poll() is not None:
            print("REA exited", c.proc.returncode)
            break
    c.proc.stdin.close()
    c.proc.wait(timeout=600)


if __name__ == "__main__":
    main()
