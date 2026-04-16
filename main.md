# opencode-chat-migrator

Migrate chat history from Qwen Code CLI storage into OpenCode storage format. Python 3.10+, no external dependencies.

## Core Logic

The script converts a flat JSONL chat history (Qwen) into a hierarchical file-per-entity structure (OpenCode). One Qwen `.jsonl` file becomes one OpenCode session with associated messages and parts.

### Pipeline

```
Qwen JSONL file                    OpenCode storage
────────────────                    ────────────────
<session>.jsonl        ──►          session/<projectID>/<sessionID>.json
  type: user           ──►            message/<sessionID>/<msgID>.json  +  part/<msgID>/*.json (text)
  type: assistant      ──►            message/<sessionID>/<msgID>.json  +  part/<msgID>/*.json (reasoning, text, tool)
  type: tool_result    ──►            (merged into previous assistant as tool part)
  type: system         ──►            (skipped)
```

### Key Transformations

| Concept | Qwen | OpenCode |
|---------|------|----------|
| **Project ID** | Directory name (`-storage-develop-rust`) | `SHA1("/storage/develop/rust")` → hex hash |
| **Session ID** | UUID filename (`1f5c2c82-...`) | `ses_<nanoid26>` |
| **Message ID** | `uuid` field | `msg_<nanoid26>` |
| **Part ID** | (inline in message) | `prt_<nanoid26>` |
| **Timestamp** | ISO 8601 (`2026-03-23T15:40:21.367Z`) | Unix ms (`1742746821367`) |
| **Parent link** | `parentUuid` (linear chain) | `parentID` (assistant → user only) |

### Message Grouping

Qwen stores a flat chain where `tool_result` records are separate entries. OpenCode embeds tool results as parts inside the assistant message. The script groups consecutive records:

```
Qwen sequence:                          OpenCode output:
────────────────                        ────────────────
user "read README"               ──►    user message    + text part
assistant (text + functionCall)  ──►    assistant msg   + reasoning + text + tool(call+result) parts
tool_result (file content)       ──►      └─ merged into tool part above
assistant (final answer)         ──►    assistant msg   + text parts
```

All assistant messages in a turn set `parentID` to the preceding user message (flat tree).

### Part Type Mapping

| Qwen part | Condition | OpenCode part type |
|-----------|-----------|--------------------|
| `{"text": "...", "thought": true}` | — | `reasoning` |
| `{"text": "..."}` | no `thought` flag | `text` |
| `{"functionCall": {...}}` | — | `tool` (with `state.input`) |
| `{"functionResponse": {...}}` | matched by call ID | merged into `tool` part (`state.output`) |

### ID Generation

IDs use a 60-character alphabet matching OpenCode's nanoid format:

```
0123456789ABCDEFGHIJKLMNOPQRSTUVWYZabcdefghijklmnopqrsuvwxyz
```

Generated with `os.urandom(26)` and modulo indexing. Three prefixes: `ses_`, `msg_`, `prt_`.

### Project Path Resolution

Qwen encodes working directories as directory names by replacing `/` with `-`:

```
-storage-develop-rust-backend-vaultwarden
  ↓ strip leading -, replace - with /, prepend /
/storage/develop/rust/backend/vaultwarden
  ↓ SHA1
e806ebcf...a314ea3
```

The `global` project (`/` path) uses the literal string `"global"` as its ID.

## Usage

```bash
# Preview what will be migrated
python3 migrate.py --dry-run

# Run migration (creates backup automatically)
python3 migrate.py

# Skip backup
python3 migrate.py --no-backup

# Custom paths
python3 migrate.py --qwen-path /path/to/qwen --opencode-path /path/to/opencode/storage
```

## Output Example

```bash
$ python3 migrate.py --dry-run

============================================================
Qwen to OpenCode Chat Migration
============================================================
[DRY RUN] No files will be written

Scanning: /home/igor/.qwen
Found 21 projects

Project: /storage/develop/rust/utils/hardlinks  [4 chats]
  +  49 msgs,  120 parts | Move all tests to /tests directory
  +  54 msgs,  145 parts | Continue from previous session
  +   3 msgs,   12 parts | Continue from previous session
  +   3 msgs,   13 parts | Continue from previous session

============================================================
Report
============================================================
Projects scanned:  21
Projects created:  21
Sessions migrated: 44
Messages created:  1122
Parts created:     2394

[DRY RUN] No changes were made.
```

## File Structure

```
opencode-chat-migrator/
├── migrate.py          # Migration script
├── main.md             # This file
└── ai/
    ├── start.md        # Original task description
    └── plan.md         # Detailed migration plan
```

## Generated OpenCode Storage Layout

```
~/.local/share/opencode/storage/
├── project/
│   └── <sha1>.json              # {id, worktree, vcs?, sandboxes, time}
├── session/
│   └── <projectID>/
│       └── ses_<nanoid>.json    # {id, slug, projectID, directory, title, time}
├── message/
│   └── <sessionID>/
│       └── msg_<nanoid>.json    # {id, role, parentID?, tokens?, finish?}
└── part/
    └── <messageID>/
        └── prt_<nanoid>.json    # {type: text|reasoning|tool, ...}
```
