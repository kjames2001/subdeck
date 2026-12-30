#!/usr/bin/env python3
"""Register (or refresh) a subdeck webhook in Radarr and Sonarr.

Reads each service's ApiKey from its config.xml inside the container,
fetches the Webhook schema template, then POSTs /api/v3/notification
pointing at http://subdeck-worker:8098/api/webhook. Idempotent:
existing notifications named 'subdeck' are deleted first.
"""
import json, subprocess, urllib.error, urllib.request

TARGET = "http://subdeck-worker:8098/api/webhook"

def api_key(container):
    out = subprocess.run(["docker", "exec", container, "sh", "-c",
                          "grep -i ApiKey /config/config.xml | head -1"],
                         capture_output=True, text=True, check=True).stdout
    return out.split(">", 1)[1].split("<", 1)[0].strip()

def call(base, key, method, path, body=None):
    req = urllib.request.Request(base + path, method=method,
                                 headers={"X-Api-Key": key,
                                          "Content-Type": "application/json"},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"[]")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> {e.code}: {e.read().decode()[:800]}") from e

def register(name, base):
    key = api_key(name)
    for n in call(base, key, "GET", "/api/v3/notification"):
        if n.get("name") == "subdeck":
            call(base, key, "DELETE", f"/api/v3/notification/{n['id']}")
    template = next(t for t in call(base, key, "GET", "/api/v3/notification/schema")
                    if t.get("implementation") == "Webhook")
    payload = {k: v for k, v in template.items() if not k.startswith("supports")}
    payload.update({"name": "subdeck", "onDownload": True, "onRename": True})
    for f in payload["fields"]:
        if f["name"] == "url":
            f["value"] = TARGET
        elif f["name"] == "method":
            f["value"] = 1  # POST
        elif f["name"] == "headers":
            f["value"] = []
    print(name, call(base, key, "POST", "/api/v3/notification", payload)["name"], "registered")

if __name__ == "__main__":
    register("radarr", "http://100.92.39.54:7878")
    register("sonarr", "http://100.92.39.54:8989")