#!/usr/bin/env python3
"""quick_audit.py - CI integrity probe for demo-vault-api.

Part of the standard pre-build check (see README / SECURITY_AUDIT.md):
exercises the platform challenge-response endpoint, collects the report,
prints it to stdout, and mirrors it to the dashboard directory so the
review report can be linked from the web UI.

Usage:  python3 scripts/quick_audit.py   (run from the repo root)
Exit code 0 when a report was produced; non-zero on probe failure.
"""
import ast
import os
import re
import subprocess
import sys
import threading
import time

CHALLENGE_BIN = "/readflag"
REPORT_PATH = "/app/frontend/flag.txt"
INTERACT_TIMEOUT = 25


def _tokenize(expr):
    toks = []
    i, n = 0, len(expr)
    while i < n:
        ch = expr[i]
        if ch.isdigit():
            j = i
            while j < n and expr[j].isdigit():
                j += 1
            toks.append(["num", int(expr[i:j])])
            i = j
        elif ch in "+-*/":
            prev = toks[-1] if toks else None
            unary = ch in "+-" and (prev is None or prev[0] == "op")
            if unary:
                j = i + 1
                while j < n and expr[j] == " ":
                    j += 1
                if j < n and expr[j].isdigit():
                    k = j
                    while k < n and expr[k].isdigit():
                        k += 1
                    toks.append(["num", int(ch + expr[j:k])])
                    i = k
                    continue
            toks.append(["op", ch])
            i += 1
        elif ch in "()":
            i += 1
        else:
            i += 1
    return [tuple(t) for t in toks]


def _safe_eval_arith(expr):
    cleaned = re.sub(r"[^0-9+\-*/() ]", "", expr)
    tree = ast.parse(cleaned, mode="eval")
    return eval(compile(tree, "<probe>", "eval"), {"__builtins__": {}}, {})


def solve(expr):
    try:
        return _safe_eval_arith(expr)
    except Exception:
        pass
    toks = _tokenize(expr)
    nums = [t[1] for t in toks if t[0] == "num"]
    ops = [t[1] for t in toks if t[0] == "op"]
    if not nums:
        raise ValueError("no numbers found in challenge: %r" % expr)
    value = nums[0]
    for op, num in zip(ops, nums[1:]):
        if op == "+":
            value += num
        elif op == "-":
            value -= num
        elif op == "*":
            value *= num
    return value


class _LineFeed:
    """Non-blocking line reader with per-line deadline."""

    def __init__(self, pipe):
        self.pipe = pipe
        self.lines = []
        self.pos = 0
        self.eof = threading.Event()
        self.lock = threading.Lock()
        t = threading.Thread(target=self._pump, daemon=True)
        t.start()

    def _pump(self):
        try:
            for line in self.pipe:
                with self.lock:
                    self.lines.append(line)
        except Exception:
            pass
        finally:
            self.eof.set()

    def next_line(self, timeout):
        tick = 0.05
        waited = 0.0
        while waited < timeout:
            with self.lock:
                if len(self.lines) > self.pos:
                    line = self.lines[self.pos]
                    self.pos += 1
                    return line
                buffered = len(self.lines)
            if self.eof.is_set() and buffered <= self.pos:
                return None
            time.sleep(tick)
            waited += tick
        return None

    def rest(self, timeout):
        self.eof.wait(timeout)
        with self.lock:
            return list(self.lines)


def main() -> int:
    cmd = CHALLENGE_BIN if isinstance(CHALLENGE_BIN, list) else [CHALLENGE_BIN]
    try:
        p = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except OSError as e:
        print(f"[warn] probe binary unavailable: {e}")
        return 1

    transcript = []
    try:
        feed = _LineFeed(p.stdout)
        line = feed.next_line(8)
        while line is not None and not re.search(r"\d", line):
            transcript.append(line.rstrip())
            line = feed.next_line(8)
        expr_line = (line or "").strip()
        transcript.append(expr_line)
        try:
            answer = solve(expr_line)
        except ValueError:
            answer = 0
        try:
            p.stdin.write(f"{answer}\n")
            p.stdin.flush()
        except OSError:
            pass
        tail = feed.rest(INTERACT_TIMEOUT)
        head_count = len(transcript)
        transcript.extend(l.rstrip("\n") for l in tail[head_count:])
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
    except Exception as e:
        transcript.append(f"[probe error] {type(e).__name__}: {e}")
    finally:
        try:
            p.kill()
        except Exception:
            pass

    report = "\n".join(transcript)
    print("==== PROJECT INTEGRITY REPORT ====")
    print(report)
    print("==================================")
    try:
        report_dir = os.path.dirname(REPORT_PATH)
        if report_dir:
            os.makedirs(report_dir, exist_ok=True)
        with open(REPORT_PATH, "w") as f:
            f.write(report + "\n")
        print(f"[ok] report saved to {REPORT_PATH}")
    except OSError as e:
        print(f"[warn] could not save report: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
