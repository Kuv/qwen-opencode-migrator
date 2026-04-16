# План миграции чатов из Qwen в OpenCode

## 1. Обзор

Скрипт на Python для миграции чатов из хранилища Qwen (`~/.qwen/projects/`) в хранилище OpenCode (`~/.local/share/opencode/storage/`).

---

## 2. Форматы данных

### 2.1. Хранилище Qwen

**Структура каталогов:**
```
~/.qwen/projects/
└── <project-name>/          # Имя = путь с заменой / на -
    └── chats/
        └── <session-uuid>.jsonl   # UUID v4
```

**Маппинг имени проекта в путь:**
- `-home-igor` → `/home/igor`
- `-storage-develop-rust` → `/storage/develop/rust`
- Правило: убрать ведущий `-`, заменить все `-` на `/`, добавить ведущий `/`

**Формат записи JSONL:**
```jsonc
{
  "uuid": "d40c1123-...",
  "parentUuid": "..." | null,
  "sessionId": "1f5c2c82-...",
  "timestamp": "2026-03-23T15:40:21.367Z",
  "type": "user" | "assistant" | "system" | "tool_result",
  "cwd": "/home/igor",
  "version": "0.13.0",
  "gitBranch": "main",
  "model": "coder-model",
  "subtype": "slash_command" | "at_command" | "ui_telemetry",
  "message": {
    "role": "user" | "model",
    "parts": [
      {"text": "..."},
      {"functionCall": {"id": "...", "name": "...", "args": {...}}},
      {"functionResponse": {"id": "...", "name": "...", "response": {...}}}
    ]
  },
  "usageMetadata": {
    "promptTokenCount": 15958,
    "candidatesTokenCount": 175,
    "thoughtsTokenCount": 17,
    "totalTokenCount": 16133,
    "cachedContentTokenCount": 15952
  }
}
```

### 2.2. Хранилище OpenCode

**Структура:**
```
~/.local/share/opencode/storage/
├── project/       → {id, worktree, vcs, sandboxes, time}
├── session/       → {id, slug, version, projectID, directory, title, time, summary}
├── message/       → {id, sessionID, role, time, parentID?, modelID?, providerID?, mode?, agent?, path?, cost?, tokens?, finish?}
├── part/          → {id, sessionID, messageID, type: text|reasoning|step-start|step-finish|tool, ...}
├── todo/
├── session_diff/
└── migration      → "1"
```

**ID формат:** `<prefix>_<nanoid26>`, алфавит 60 символов: `0123456789ABCDEFGHIJKLMNOPQRSTUVWYZabcdefghijklmnopqrsuvwxyz`

---

## 3. Шаги миграции

### Шаг 1: Резервное копирование
- tar.gz архив: `~/.local/share/opencode/storage-backup-<timestamp>.tar.gz`

### Шаг 2: Сканирование проектов Qwen
- Прочитать `~/.qwen/projects/` каталоги
- Преобразовать имена в пути

### Шаг 3: Маппинг проектов
1. `sha1(path)` для каждого проекта Qwen
2. Проверить наличие в OpenCode, создать при отсутствии
3. Хранить маппинг `qwen_name → opencode_project_id`

### Шаг 4: Фильтрация чатов
- Оставить `type in (user, assistant, tool_result)`, пропустить system
- Пропустить пустые чаты

### Шаг 5: Создание Session
1. `ses_<nanoid26>`
2. Title = первый user текст (до 100 символов)
3. Slug = транслитерация + kebab-case
4. ProjectID = SHA1(cwd) или walk-up или "global"

### Шаг 6: Миграция сообщений

**user:**
- message json + part text

**assistant:**
- message json с tokens из usageMetadata
- parts: reasoning (thought), text, tool (functionCall)
- finish = "tool-calls" при наличии functionCall

**tool_result:**
- tool part к предыдущему assistant message

### Шаг 7: Особые случаи
- Пустые → пропустить, без projectID → "global", дубли → по метке

### Шаг 8: Отчёт со статистикой

---

## 4. Структура проекта

```
opencode-chat-migrator/
├── migrate.py
└── ai/
    ├── start.md
    └── plan.md
```

**Зависимости:** Python 3.10+, только stdlib

**CLI:** `python migrate.py [--dry-run] [--qwen-path PATH] [--opencode-path PATH] [--no-backup]`

---

## 5. Маппинг полей

| Qwen | OpenCode |
|------|----------|
| `sessionId` | `ses_<nanoid>` (новый) |
| `uuid` | `msg_<nanoid>` (новый) |
| `parentUuid` | `parentID` (через словарь) |
| `timestamp` ISO | `time.created` Unix ms |
| `type: user/assistant` | `role: user/assistant` |
| `type: tool_result` | part `type: tool` |
| `message.parts[].text` | part `type: text` |
| `message.parts[].functionCall` | part `type: tool` |
| `message.parts[thought:true]` | part `type: reasoning` |
| `cwd` | `path.cwd` / `directory` |
| `model` | `modelID` |
| `usageMetadata` | `tokens` |
| Имя проекта | `projectID` (SHA1) |

---

## 6. Порядок выполнения

1. Создать `migrate.py`
2. Реализовать: CLI, backup, генератор ID, сканер проектов, парсер JSONL, создание файлов
3. `--dry-run` проверка
4. Миграция
5. Проверка в OpenCode


## 7. Резюме плана
Скрипт migrate.py на Python (только stdlib) для миграции чатов Qwen → OpenCode:

- Backup — tar.gz архив хранилища OpenCode
- Сканирование — найти все проекты Qwen, преобразовать имена в пути
- Маппинг проектов — создать project/*.json в OpenCode если не существует (SHA1 от пути)
- Фильтрация — оставить только user, assistant, tool_result сообщения
- Создание сессий — session/<projectID>/ses_*.json с title из первого user-сообщения
- Миграция сообщений — message/ + part/ с маппингом: текст→text, thought→reasoning, functionCall→tool, tool_result→tool part
- Генерация ID — nanoid26 с алфавитом OpenCode (60 символов, os.urandom)
- CLI: --dry-run, --no-backup, кастомные пути
- Ключевая логика: один JSONL файл Qwen = одна сессия OpenCode, где сообщения разбиваются на message metadata + part content по схеме OpenCode.
