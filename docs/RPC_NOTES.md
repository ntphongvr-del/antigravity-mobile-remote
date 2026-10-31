# Antigravity Connect-RPC & State Watcher Notes (v1.3.0)

## 1. Connect-RPC Methods (LanguageServerService)

Antigravity runs an internal Connect-RPC Language Server (`language_server.exe`) on PC via HTTPS (localhost with self-signed certificate, requiring `X-Codeium-Csrf-Token` and `Connect-Protocol-Version: 1`).

Through binary symbol inspection and local server probing, the following methods were examined:

### 1.1 Stop / Cancel Cascade Execution (VERIFIED LIVE)
- **Method:** `/exa.language_server_pb.LanguageServerService/CancelCascadeInvocation`
- **Payload:** `{"cascadeId": "<conversation_id>"}`
- **Live Test Evidence:** Verified live on PC. Calling this method against an active cascade turn immediately cancels and interrupts execution without process deadlocks.
- **Alternative Methods in Binary:** `ForceStopCascadeTree`, `CancelCascadeSteps`.

### 1.2 User Continuation Message Dispatch (VERIFIED LIVE)
- **Method:** `/exa.language_server_pb.LanguageServerService/SendUserCascadeMessage`
- **Payload:**
  ```json
  {
    "cascadeId": "<conversation_id>",
    "items": [{"text": "<message_text>"}]
  }
  ```
- **Live Test Evidence:** Verified live. Wakes up the agent core, feeding user prompt or decision into the LLM context.
- **Guardrail:** In v1.3.0, mobile approval/rejection fallback messages are sent **only when the agent is in `waiting_approval` state**, never mid-run.

### 1.3 Step-Approval RPC (`HandleCascadeUserInteraction`) (PROBED & SCHEMA VERIFIED; NOT YET VERIFIED LIVE)
- **Method:** `/exa.language_server_pb.LanguageServerService/HandleCascadeUserInteraction`
- **Protobuf Request Definition:** `HandleCascadeUserInteractionRequest`
  - `cascadeId`: string (conversation / cascade ID)
  - `interaction`: `exa.cortex_pb.CascadeUserInteraction`
    - `stepIndex`: int (step index in the trajectory)
    - `approvalInteraction`: `exa.cortex_pb.ApprovalInteraction`
      - `confirm`: bool (`true` to approve, `false` to reject)
- **Probe Evidence:**
  - Method presence confirmed in binary export table and Connect-RPC dispatcher.
  - Probing `POST /exa.language_server_pb.LanguageServerService/HandleCascadeUserInteraction` with empty body yields HTTP 400:
    ```json
    {"code":"invalid_argument","message":"invalid_argument: conversation id is required"}
    ```
  - Probing with `cascadeId` and a dummy UUID yields HTTP 500:
    ```json
    {"code":"unknown","message":"run state not found"}
    ```
    This confirms that the server unmarshals the JSON request according to the schema and evaluates in-memory run state.
  - **Important Note:** While presence, endpoint routing, and schema unmarshaling were probed, step approval on a **live waiting step is NOT yet verified live** (requires an active paused tool execution in memory at probe time). Therefore, the bridge attempts `HandleCascadeUserInteraction` first, and if not confirmed (status != 200), falls back to sending a continuation message via `SendUserCascadeMessage` while in `waiting_approval` state. If both fail, the step remains pending and returns HTTP 502.

### 1.4 Reactive Trajectory Streams
- Methods like `StreamUserTrajectoryReactiveUpdatesConnection` and `StreamCascadeReactiveUpdates` use persistent HTTP/2 bidirectional streaming designed for the VS Code extension webview client. Unary HTTP/1.1 callers hold open persistent connections.

---

## 2. Agent State Watcher Architecture

To guarantee 100% stability without race conditions or process deadlocks, `bridge/agent_watcher.py` implements a hybrid architecture:

1. **State & Trajectory Tailing (Zero-Deadlock Source of Truth):**
   - Tails `~/.gemini/antigravity/brain/<convo_id>/.system_generated/logs/transcript.jsonl` using seek-from-end (reading only the last 64 KB, not the full file).
   - Inspects the latest step entries:
     - `type == "PLANNER_RESPONSE"` with `tool_calls` requiring user action or `ask_question` -> **`waiting_approval`** / **`approval_needed`**.
     - `status == "RUNNING"` -> **`running`**.
     - `status == "DONE"` -> **`done`**.
     - `status == "ERROR"` or `type == "ERROR_MESSAGE"` -> **`error`**.
2. **Step Index Binding & Stale Invalidation:**
   - Every pending approval item is bound to its trajectory `step_index`.
   - When the transcript moves past that step (`max_step > pending.step_index`), the step is marked `stale`. Approving or rejecting a stale step returns `409 Conflict`.
3. **Destructive Command Detection & Server-Side Precondition:**
   - Detects commands matching `Remove-Item`, `rmdir`, `rd /s`, `del`, `rm`, `format`, `git clean -f`, `git push --force`, `git reset --hard`, `mkfs`, `shutdown`, `chmod -R`, `chown -R`, `curl|sh`, `drop table`, `drop database`.
   - Evaluates the command on the extracted command string (not `str(dict)`).
   - Server enforces `{"confirm_destructive": true}` on approval; missing confirmation returns `428 Precondition Required`.
4. **Locking & Concurrency:**
   - `self.lock` is released before making any network RPC calls.
   - Long-poll `/api/remote/events` validates finite timeout and caps concurrent waiters (4 per device, 32 total; excess returns `429 Too Many Requests`).
   - Pending items older than 1 hour are automatically pruned.
   - If both RPC and fallback fail, item status is reverted to `pending` and HTTP 502 is returned.
