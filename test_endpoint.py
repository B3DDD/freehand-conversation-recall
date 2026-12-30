import json, urllib.request
token = "W7qcQd0Qmf8kyPfhWTg1D2OXXVQ5byVk"
base = "http://127.0.0.1:8312"
def get(path):
    req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token, "Host": "127.0.0.1:8312"})
    return urllib.request.urlopen(req, timeout=20).read()
r = json.loads(get("/api/recall?q=hello&limit=40").decode("utf-8"))
print("recall totalMatches:", r.get("totalMatches"), "results:", len(r.get("results", [])))
for x in r.get("results", [])[:3]:
    print(" -", x["id"], "|", x["title"], "| snippets:", len(x["snippets"]))
    for s in x["snippets"][:2]:
        print("     [%s #%s] %s" % (s["role"], s["seq"], s["text"]))
appjs = get("/app.js").decode("utf-8")
print("app.js has conversationRecall:", "function conversationRecall" in appjs)
print("app.js has revealRecallMessage:", "function revealRecallMessage" in appjs)
index = get("/").decode("utf-8")
print("index has #recall button:", 'id="recall"' in index)
