#!/usr/bin/env python3
# Copyright 2026 James Casey
# SPDX-License-Identifier: Apache-2.0
"""Stands in for the model in ClaudeSandboxIntegrationTest: has the CLI use the tools in the JSON
file given, one after the other. Prints its port, and ends when its input does."""
import http.server, json, os, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
from check_claude_sandbox import Model, Step

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
with open(sys.argv[1]) as f:
    server.steps = [Step(each["tool"], each["input"]) for each in json.load(f)]
server.handle_error = lambda *_: None
threading.Thread(target=server.serve_forever, daemon=True).start()
print(server.server_port, flush=True)
sys.stdin.read()
