#!/usr/bin/env python3
"""Migrate chats from Qwen storage to OpenCode storage format."""

import argparse
import hashlib
import json
import os
import random
import sys
import tarfile
import time
from datetime import datetime
from pathlib import Path

NANOID_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWYZabcdefghijklmnopqrsuvwxyz"
NANOID_SIZE = 26

ADJECTIVES = [
    "calm",
    "proud",
    "hidden",
    "swift",
    "bold",
    "dark",
    "bright",
    "quiet",
    "wild",
    "gentle",
    "cold",
    "warm",
    "ancient",
    "modern",
    "brave",
    "shy",
    "deep",
    "vast",
    "keen",
    "fair",
    "pure",
    "rare",
    "still",
    "noble",
    "crisp",
    "soft",
    "firm",
    "fresh",
    "grand",
    "ripe",
    "clear",
    "light",
    "faint",
    "sharp",
    "slow",
    "quick",
    "blank",
    "solid",
    "gray",
    "gold",
]

NOUNS = [
    "rocket",
    "cactus",
    "wolf",
    "eagle",
    "river",
    "moon",
    "star",
    "tree",
    "stone",
    "cloud",
    "flame",
    "frost",
    "hawk",
    "bear",
    "lion",
    "fox",
    "deer",
    "owl",
    "crow",
    "peak",
    "wave",
    "wind",
    "spark",
    "ember",
    "gem",
    "pearl",
    "shell",
    "reed",
    "pine",
    "oak",
    "mist",
    "dust",
    "forge",
    "haven",
    "marsh",
    "ridge",
    "shore",
    "grove",
    "brook",
    "dawn",
]


def nanoid():
    return "".join(
        NANOID_ALPHABET[b % len(NANOID_ALPHABET)] for b in os.urandom(NANOID_SIZE)
    )


def gen_id(prefix):
    return f"{prefix}_{nanoid()}"


def qwen_name_to_path(name):
    stripped = name.lstrip("-")
    return "/" + stripped.replace("-", "/")


def path_to_project_id(path):
    if path == "/":
        return "global"
    return hashlib.sha1(path.encode()).hexdigest()


def iso_to_ms(iso_str):
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return int(dt.timestamp() * 1000)


def now_ms():
    return int(time.time() * 1000)


def generate_slug():
    return f"{random.choice(ADJECTIVES)}-{random.choice(NOUNS)}"


def backup_storage(storage_path):
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = storage_path.parent / f"storage-backup-{ts}.tar.gz"
    print(f"Creating backup: {backup_path}")
    with tarfile.open(backup_path, "w:gz") as tar:
        tar.add(str(storage_path), arcname="storage")
    return backup_path


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def scan_qwen_projects(qwen_path):
    projects = {}
    projects_dir = qwen_path / "projects"
    if not projects_dir.exists():
        return projects
    for entry in sorted(projects_dir.iterdir()):
        if not entry.is_dir():
            continue
        chats_dir = entry / "chats"
        if not chats_dir.exists():
            continue
        chat_files = sorted(chats_dir.glob("*.jsonl"))
        if chat_files:
            projects[entry.name] = {
                "path": qwen_name_to_path(entry.name),
                "chats": chat_files,
            }
    return projects


def load_existing_projects(storage_path):
    projects = {}
    project_dir = storage_path / "project"
    if not project_dir.exists():
        return projects
    for f in project_dir.glob("*.json"):
        with open(f) as fp:
            data = json.load(fp)
            projects[data["id"]] = data
    return projects


def ensure_project(storage_path, project_id, project_path, existing):
    if project_id in existing:
        return project_id
    project_data = {
        "id": project_id,
        "worktree": project_path,
        "sandboxes": [],
        "time": {
            "created": now_ms(),
            "updated": now_ms(),
        },
    }
    if (Path(project_path) / ".git").exists():
        project_data["vcs"] = "git"
    write_json(storage_path / "project" / f"{project_id}.json", project_data)
    existing[project_id] = project_data
    return project_id


def get_first_user_text(records):
    for rec in records:
        if rec.get("type") != "user":
            continue
        parts = rec.get("message", {}).get("parts", [])
        for part in parts:
            text = part.get("text", "").strip()
            if not text:
                continue
            if text.startswith("\n--- Content from referenced files ---"):
                continue
            if text.startswith("\nContent from "):
                continue
            return text[:100]
    return "Migrated chat"


def parse_chat(chat_file):
    records = []
    with open(chat_file) as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"  Warning: invalid JSON at {chat_file.name}:{line_num}: {e}")
    return records


def build_tool_result_map(filtered, start_idx):
    tool_results = {}
    j = start_idx
    while j < len(filtered) and filtered[j]["type"] == "tool_result":
        for part in filtered[j].get("message", {}).get("parts", []):
            fr = part.get("functionResponse")
            if fr:
                tool_results[fr["id"]] = fr
        j += 1
    return tool_results, j


def extract_tool_output(response):
    if isinstance(response, dict):
        return response.get("output", json.dumps(response, ensure_ascii=False))
    if isinstance(response, str):
        return response
    return json.dumps(response, ensure_ascii=False)


def make_user_message(rec, session_id, directory):
    msg_id = gen_id("msg")
    ts = iso_to_ms(rec["timestamp"])

    msg_data = {
        "id": msg_id,
        "sessionID": session_id,
        "role": "user",
        "time": {"created": ts},
        "agent": "code",
        "model": {
            "providerID": "qwen",
            "modelID": "coder-model",
        },
    }

    parts = []
    for p in rec.get("message", {}).get("parts", []):
        if "text" in p:
            parts.append(
                {
                    "id": gen_id("prt"),
                    "sessionID": session_id,
                    "messageID": msg_id,
                    "type": "text",
                    "text": p["text"],
                }
            )

    return msg_id, msg_data, parts


def make_assistant_message(rec, session_id, directory, parent_id, tool_results):
    msg_id = gen_id("msg")
    ts = iso_to_ms(rec["timestamp"])
    usage = rec.get("usageMetadata", {})
    has_tool_calls = False

    parts = []
    for p in rec.get("message", {}).get("parts", []):
        if p.get("thought") and "text" in p:
            parts.append(
                {
                    "id": gen_id("prt"),
                    "sessionID": session_id,
                    "messageID": msg_id,
                    "type": "reasoning",
                    "text": p["text"],
                }
            )
        elif "text" in p:
            parts.append(
                {
                    "id": gen_id("prt"),
                    "sessionID": session_id,
                    "messageID": msg_id,
                    "type": "text",
                    "text": p["text"],
                }
            )
        elif "functionCall" in p:
            has_tool_calls = True
            fc = p["functionCall"]
            output = ""
            if fc["id"] in tool_results:
                output = extract_tool_output(tool_results[fc["id"]].get("response", ""))
            parts.append(
                {
                    "id": gen_id("prt"),
                    "sessionID": session_id,
                    "messageID": msg_id,
                    "type": "tool",
                    "callID": fc["id"],
                    "tool": fc["name"],
                    "state": {
                        "status": "completed",
                        "input": fc.get("args", {}),
                        "output": output,
                        "title": fc["name"],
                    },
                }
            )

    completed_ts = ts + 1

    msg_data = {
        "id": msg_id,
        "sessionID": session_id,
        "role": "assistant",
        "time": {
            "created": ts,
            "completed": completed_ts,
        },
        "parentID": parent_id,
        "modelID": rec.get("model", "coder-model"),
        "providerID": "qwen",
        "mode": "code",
        "agent": "code",
        "path": {
            "cwd": rec.get("cwd", directory),
            "root": rec.get("cwd", directory),
        },
        "cost": 0,
        "tokens": {
            "input": usage.get("promptTokenCount", 0),
            "output": usage.get("candidatesTokenCount", 0),
            "reasoning": usage.get("thoughtsTokenCount", 0),
            "cache": {
                "read": usage.get("cachedContentTokenCount", 0),
                "write": 0,
            },
        },
        "finish": "tool-calls" if has_tool_calls else "stop",
    }

    return msg_id, msg_data, parts


def migrate_chat(storage_path, chat_file, project_id, directory, dry_run=False):
    records = parse_chat(chat_file)
    filtered = [
        r for r in records if r.get("type") in ("user", "assistant", "tool_result")
    ]
    if not filtered:
        return None

    session_id = gen_id("ses")
    title = get_first_user_text(records)
    first_ts = iso_to_ms(filtered[0]["timestamp"])
    last_ts = iso_to_ms(filtered[-1]["timestamp"])

    if not dry_run:
        session_data = {
            "id": session_id,
            "slug": generate_slug(),
            "version": "1.0.0",
            "projectID": project_id,
            "directory": directory,
            "title": title,
            "time": {"created": first_ts, "updated": last_ts},
        }
        write_json(
            storage_path / "session" / project_id / f"{session_id}.json",
            session_data,
        )

    stats = {"messages": 0, "parts": 0}
    last_user_msg_id = None
    i = 0

    while i < len(filtered):
        rec = filtered[i]

        if rec["type"] == "user":
            msg_id, msg_data, parts = make_user_message(rec, session_id, directory)
            if not dry_run:
                write_json(
                    storage_path / "message" / session_id / f"{msg_id}.json",
                    msg_data,
                )
                for p in parts:
                    write_json(
                        storage_path / "part" / msg_id / f"{p['id']}.json",
                        p,
                    )
            stats["messages"] += 1
            stats["parts"] += len(parts)
            last_user_msg_id = msg_id
            i += 1

        elif rec["type"] == "assistant":
            tool_results, next_i = build_tool_result_map(filtered, i + 1)
            msg_id, msg_data, parts = make_assistant_message(
                rec,
                session_id,
                directory,
                last_user_msg_id,
                tool_results,
            )
            if not dry_run:
                write_json(
                    storage_path / "message" / session_id / f"{msg_id}.json",
                    msg_data,
                )
                for p in parts:
                    write_json(
                        storage_path / "part" / msg_id / f"{p['id']}.json",
                        p,
                    )
            stats["messages"] += 1
            stats["parts"] += len(parts)
            i = next_i

        else:
            i += 1

    return {
        "session_id": session_id,
        "messages": stats["messages"],
        "parts": stats["parts"],
        "title": title,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Migrate chats from Qwen to OpenCode storage"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview without writing files",
    )
    parser.add_argument(
        "--qwen-path",
        type=Path,
        default=Path.home() / ".qwen",
        help="Qwen storage path (default: ~/.qwen)",
    )
    parser.add_argument(
        "--opencode-path",
        type=Path,
        default=Path.home() / ".local" / "share" / "opencode" / "storage",
        help="OpenCode storage path",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Skip backup",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("Qwen to OpenCode Chat Migration")
    print("=" * 60)
    if args.dry_run:
        print("[DRY RUN] No files will be written")
    print()

    if not args.no_backup and not args.dry_run:
        if args.opencode_path.exists():
            backup_storage(args.opencode_path)
            print()
        else:
            print("OpenCode storage not found, skipping backup\n")

    print(f"Scanning: {args.qwen_path}")
    projects = scan_qwen_projects(args.qwen_path)
    print(f"Found {len(projects)} projects\n")

    existing = {}
    if args.opencode_path.exists():
        existing = load_existing_projects(args.opencode_path)
    if "global" not in existing and not args.dry_run:
        ensure_project(args.opencode_path, "global", "/", existing)

    total_sessions = 0
    total_messages = 0
    total_parts = 0
    projects_created = 0

    for qwen_name in sorted(projects):
        info = projects[qwen_name]
        project_path = info["path"]
        project_id = path_to_project_id(project_path)

        is_new = project_id not in existing
        if not args.dry_run:
            ensure_project(args.opencode_path, project_id, project_path, existing)
        if is_new:
            projects_created += 1

        print(f"Project: {project_path}  [{len(info['chats'])} chats]")

        for chat_file in info["chats"]:
            result = migrate_chat(
                args.opencode_path,
                chat_file,
                project_id,
                project_path,
                dry_run=args.dry_run,
            )
            if result:
                total_sessions += 1
                total_messages += result["messages"]
                total_parts += result["parts"]
                print(
                    f"  + {result['messages']:>3} msgs, {result['parts']:>4} parts | {result['title'][:70]}"
                )
            else:
                print(f"  - skipped (empty): {chat_file.name}")

    print()
    print("=" * 60)
    print("Report")
    print("=" * 60)
    print(f"Projects scanned:  {len(projects)}")
    print(f"Projects created:  {projects_created}")
    print(f"Sessions migrated: {total_sessions}")
    print(f"Messages created:  {total_messages}")
    print(f"Parts created:     {total_parts}")
    if args.dry_run:
        print("\n[DRY RUN] No changes were made.")


if __name__ == "__main__":
    main()
