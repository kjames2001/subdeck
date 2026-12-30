#!/usr/bin/env python3
import json, subprocess, urllib.request, urllib.error
out = subprocess.run(["docker", "exec", "radarr", "sh", "-c",
                      "grep -i ApiKey /config/config.xml | head -1"],
                     capture_output=True, text=True, check=True).stdout
key = out.split(">", 1)[1].split("<", 1)[0].strip()
payload = {"name": "subdeck", "implementation": "Webhook", "configContract": "WebhookSettings", "enableOn": True,
           "tags": [], "fields": [
               {"name": "url", "value": "http://subdeck-worker:8098/api/webhook"},
               {"name": "method", "value": "Post"},
               {"name": "headers", "value": ""},
               {"name": "payload", "value": "Generic"},
               {"name": "username", "value": ""},
               {"name": "password", "value": ""},
               {"name": "includeProfile", "value": True}],
           "onMovieFile": True, "onEpisodeFile": False,
           "onRename": True, "onDownload": True, "onHealthIssue": False}
req = urllib.request.Request("http://100.92.39.54:7878/api/v3/notification",
                             method="POST", headers={"X-Api-Key": key, "Content-Type": "application/json"},
                             data=json.dumps(payload).encode())
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        print(r.status, r.read()[:500])
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode()[:1500])