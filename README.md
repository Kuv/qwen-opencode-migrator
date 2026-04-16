migrate.py is ready. Here's the summary:

Script: migrate.py — Python 3.10+ (stdlib only)

What it does:

Scans 21 Qwen projects, migrates 44 non-empty chats (75 total, 31 empty skipped)
Creates 1122 messages and 2394 parts in OpenCode format
Generates proper session/, message/, part/, project/ structure
CLI:

```shell
python3 migrate.py [--dry-run] [--qwen-path PATH] [--opencode-path PATH] [--no-backup]
```

Key features:

Backup before migration (tar.gz, disable with --no-backup)
``--dry-run for preview``

Maps Qwen JSONL → OpenCode messages + parts (text, reasoning, tool calls/results)
Project ID = SHA1(path), session slugs = random adjective-noun
To run the actual migration:

`python3 migrate.py`
