#!/usr/bin/env python3
"""
setup_nifi_flow.py
==================
Programmatically configures the NiFi flow via REST API.

Pipeline created
----------------
  HTTP POST :8888/ingest
      │
      ▼
  [ListenHTTP]  ← receives JSON {text, id?, source?, collection?}
      │ success
      ▼
  [ExecuteGroovyScript]
      │  calls embedding-service → formats for Milvus REST API
      │ success
      ▼
  [InvokeHTTP]  → POST http://milvus:19530/v2/vectordb/entities/insert
      │
  [LogAttribute] (success + failure)

Usage
-----
    pip install requests
    python scripts/setup_nifi_flow.py [--nifi https://localhost:8443]
"""

import argparse
import json
import time
import urllib3

import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ── Groovy script embedded in the ExecuteGroovyScript processor ──────────────
# It:
#   1. Reads the incoming flowfile (JSON from ListenHTTP)
#   2. Calls the embedding-service /embed endpoint
#   3. Builds the Milvus v2 insert JSON
#   4. Writes it back as the flowfile content
GROOVY_SCRIPT = r"""
import groovy.json.JsonSlurper
import groovy.json.JsonOutput
import java.util.UUID

def flowFile = session.get()
if (!flowFile) return

def slurper = new JsonSlurper()

// ── 1. Read input JSON ───────────────────────────────────────────────────────
def rawBytes = []
session.read(flowFile, { inputStream ->
    rawBytes = inputStream.bytes
} as org.apache.nifi.processor.io.InputStreamCallback)

def input
try {
    input = slurper.parseText(new String(rawBytes, 'UTF-8'))
} catch (Exception e) {
    log.error("Failed to parse input JSON: ${e.message}")
    session.transfer(flowFile, REL_FAILURE)
    return
}

def text       = input.text       ?: ''
def docId      = input.id         ?: UUID.randomUUID().toString()
def source     = input.source     ?: ''
def collection = input.collection ?: 'documents'

if (!text) {
    log.warn("Empty text field — skipping")
    session.transfer(flowFile, REL_FAILURE)
    return
}

// ── 2. Call embedding-service ────────────────────────────────────────────────
def embedUrl  = 'http://embedding-service:8080/embed'
def embedBody = JsonOutput.toJson([texts: [text]])

def embeddingResponse
try {
    def conn = new URL(embedUrl).openConnection() as HttpURLConnection
    conn.requestMethod  = 'POST'
    conn.doOutput       = true
    conn.connectTimeout = 10_000
    conn.readTimeout    = 30_000
    conn.setRequestProperty('Content-Type', 'application/json')
    conn.outputStream.withWriter('UTF-8') { it.write(embedBody) }
    embeddingResponse = slurper.parse(conn.inputStream, 'UTF-8')
    conn.disconnect()
} catch (Exception e) {
    log.error("Embedding service error: ${e.message}")
    session.transfer(flowFile, REL_FAILURE)
    return
}

def vector = embeddingResponse?.embeddings?.get(0)
if (!vector) {
    log.error("No embedding returned")
    session.transfer(flowFile, REL_FAILURE)
    return
}

// ── 3. Build Milvus insert payload ───────────────────────────────────────────
def milvusPayload = JsonOutput.toJson([
    collectionName: collection,
    data: [[
        id    : docId,
        text  : text,
        source: source,
        vector: vector,
    ]]
])

// ── 4. Write Milvus payload as new flowfile content ──────────────────────────
flowFile = session.write(flowFile, { _, outputStream ->
    outputStream.write(milvusPayload.getBytes('UTF-8'))
} as org.apache.nifi.processor.io.StreamCallback)

flowFile = session.putAttribute(flowFile, 'collection', collection)
flowFile = session.putAttribute(flowFile, 'doc.id', docId)
flowFile = session.putAttribute(flowFile, 'mime.type', 'application/json')
session.transfer(flowFile, REL_SUCCESS)
"""


# ── NiFi REST API helpers ────────────────────────────────────────────────────

class NiFiClient:
    def __init__(self, base_url: str, username: str, password: str):
        self.base = base_url.rstrip("/")
        self.token = self._get_token(username, password)
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    def _get_token(self, username: str, password: str) -> str:
        resp = requests.post(
            f"{self.base}/access/token",
            data={"username": username, "password": password},
            verify=False,
            timeout=10,
        )
        resp.raise_for_status()
        return resp.text.strip()

    def get(self, path: str) -> dict:
        r = requests.get(f"{self.base}{path}", headers=self.headers, verify=False)
        r.raise_for_status()
        return r.json()

    def post(self, path: str, body: dict) -> dict:
        r = requests.post(
            f"{self.base}{path}",
            headers=self.headers,
            data=json.dumps(body),
            verify=False,
        )
        r.raise_for_status()
        return r.json()

    def put(self, path: str, body: dict) -> dict:
        r = requests.put(
            f"{self.base}{path}",
            headers=self.headers,
            data=json.dumps(body),
            verify=False,
        )
        r.raise_for_status()
        return r.json()


def wait_for_nifi(base_url: str, timeout: int = 300) -> None:
    print(f"Waiting for NiFi at {base_url} …", end="", flush=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            requests.get(f"{base_url}/flow/status", verify=False, timeout=5)
            print(" ready!")
            return
        except Exception:
            print(".", end="", flush=True)
            time.sleep(5)
    print()
    raise RuntimeError("NiFi did not become ready in time.")


def create_processor(client: NiFiClient, pg_id: str, proc_type: str,
                     name: str, position: dict, props: dict,
                     auto_terminate: list[str] | None = None) -> str:
    body = {
        "revision": {"version": 0},
        "component": {
            "type": proc_type,
            "name": name,
            "position": position,
            "config": {
                "properties": props,
                "autoTerminatedRelationships": auto_terminate or [],
            },
        },
    }
    resp = client.post(f"/process-groups/{pg_id}/processors", body)
    pid = resp["id"]
    print(f"  ✓ Processor '{name}' ({pid[:8]}…)")
    return pid


def connect(client: NiFiClient, pg_id: str, src: str, dst: str,
            relationships: list[str]) -> None:
    body = {
        "revision": {"version": 0},
        "component": {
            "source": {"id": src, "groupId": pg_id, "type": "PROCESSOR"},
            "destination": {"id": dst, "groupId": pg_id, "type": "PROCESSOR"},
            "selectedRelationships": relationships,
            "backPressureObjectThreshold": "10000",
            "backPressureDataSizeThreshold": "1 GB",
        },
    }
    client.post(f"/process-groups/{pg_id}/connections", body)
    print(f"  ✓ Connection {src[:8]}… → {dst[:8]}…  [{', '.join(relationships)}]")


def start_processor(client: NiFiClient, proc_id: str, name: str) -> None:
    resp = client.get(f"/processors/{proc_id}")
    version = resp["revision"]["version"]
    client.put(
        f"/processors/{proc_id}/run-status",
        {"revision": {"version": version}, "state": "RUNNING"},
    )
    print(f"  ▶ Started '{name}'")


def setup_flow(nifi_url: str, username: str, password: str) -> None:
    api_url = f"{nifi_url.rstrip('/')}/nifi-api"

    wait_for_nifi(api_url)
    client = NiFiClient(api_url, username, password)

    # Root process group
    root_id = client.get("/flow/process-groups/root")["processGroupFlow"]["id"]
    print(f"\nRoot PG: {root_id[:8]}…")

    # Create our named process group
    pg_body = {
        "revision": {"version": 0},
        "component": {
            "name": "Milvus Vector Ingestion",
            "position": {"x": 300.0, "y": 200.0},
        },
    }
    pg_resp = client.post(f"/process-groups/{root_id}/process-groups", pg_body)
    pg_id = pg_resp["id"]
    print(f"Process group 'Milvus Vector Ingestion' created ({pg_id[:8]}…)\n")

    # ── Processors ─────────────────────────────────────────────────────────────

    print("Creating processors …")

    listen_id = create_processor(
        client, pg_id,
        "org.apache.nifi.processors.standard.ListenHTTP",
        "Receive via HTTP",
        {"x": 100.0, "y": 100.0},
        {
            "Base Path": "ingest",
            "Listening Port": "8888",
            "Return Code": "200",
        },
        auto_terminate=["dropped"],
    )

    groovy_id = create_processor(
        client, pg_id,
        "org.apache.nifi.processors.script.ExecuteScript",
        "Embed + format for Milvus",
        {"x": 400.0, "y": 100.0},
        {
            "Script Engine": "Groovy",
            "Script Body": GROOVY_SCRIPT,
        },
    )

    milvus_id = create_processor(
        client, pg_id,
        "org.apache.nifi.processors.standard.InvokeHTTP",
        "Insert into Milvus",
        {"x": 700.0, "y": 100.0},
        {
            "HTTP Method": "POST",
            "Remote URL": "http://milvus:19530/v2/vectordb/entities/insert",
            "Content-Type": "application/json",
        },
        auto_terminate=["Response", "No Retry", "Retry", "Failure"],
    )

    log_id = create_processor(
        client, pg_id,
        "org.apache.nifi.processors.standard.LogAttribute",
        "Log Result",
        {"x": 1000.0, "y": 100.0},
        {
            "Log Level": "info",
            "Attributes to Log": "doc.id,collection,http.status.code",
        },
        auto_terminate=["success"],
    )

    # ── Connections ────────────────────────────────────────────────────────────

    print("\nCreating connections …")
    connect(client, pg_id, listen_id, groovy_id, ["success"])
    connect(client, pg_id, groovy_id, milvus_id, ["success"])
    connect(client, pg_id, groovy_id, log_id, ["failure"])
    connect(client, pg_id, milvus_id, log_id, ["Original"])

    # ── Start processors ───────────────────────────────────────────────────────

    print("\nStarting processors …")
    for pid, name in [
        (groovy_id, "Embed + format for Milvus"),
        (milvus_id, "Insert into Milvus"),
        (log_id, "Log Result"),
        (listen_id, "Receive via HTTP"),
    ]:
        start_processor(client, pid, name)

    print(f"""
╔══════════════════════════════════════════════════════════════╗
║  NiFi flow is live!                                          ║
║                                                              ║
║  Ingest endpoint:                                            ║
║    POST http://localhost:8888/ingest                         ║
║                                                              ║
║  Payload:                                                    ║
║    {{                                                          ║
║      "text":       "Your text here",                         ║
║      "id":         "optional-doc-id",                        ║
║      "source":     "optional-source-tag",                    ║
║      "collection": "documents"                               ║
║    }}                                                          ║
║                                                              ║
║  NiFi UI: https://localhost:8443/nifi  (admin/adminpassword123)
╚══════════════════════════════════════════════════════════════╝
""")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--nifi", default="https://127.0.0.1:8443")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="adminpassword123")
    args = parser.parse_args()
    setup_flow(args.nifi, args.username, args.password)


if __name__ == "__main__":
    main()
