# BY GameDev Registry

Это исследовательский проект, основанный на источниках OSINT, с целью поиска
игр, создатели которых имеют белорусские корни. Реестр охватывает связанные с
Беларусью компании, игры и специалистов. Публикуемая запись должна иметь
атомарные claims, точные публичные источники и короткие подтверждающие
фрагменты.

- Сайт: [poisk-igr.vercel.app](https://poisk-igr.vercel.app)
- Публичный репозиторий: [sergeionlyart/POISK-IGR](https://github.com/sergeionlyart/POISK-IGR)

Весь основной контур работает локально и не требует API-ключа: строгая схема,
импорт, SQLite, QA, JSON/CSV-экспорт, трассы и 53 offline-eval кейса. Код не
читает переменные с ключами и не отправляет API-запросы.

## Быстрый запуск

```bash
uv sync --dev
uv run pytest
uv run ruff check .
uv run python -m evals.run_local
```

Импорт первого сырого пакета всегда понижает claims до C/pending. Исходная
оценка исследователя сохраняется только как метаданные для следующей проверки:

```bash
uv run by-gamedev-registry ingest-candidates \
  research/batch_01_candidates.json \
  --database data/registry.sqlite \
  --bundle-output data/batch_01_candidate_bundle.json \
  --report reports/batch_01_ingest.json \
  --trace traces/workflow.jsonl
```

Игры, люди и публичные корпоративные контакты проходят отдельные строгие
ingest/review-команды:

```bash
uv run by-gamedev-registry ingest-games \
  research/batch_games_01_candidates.json \
  --database data/registry.sqlite

uv run by-gamedev-registry review-games \
  research/batch_games_01_candidates.json \
  research/reviews/batch_games_01_review.json \
  --database data/registry.sqlite

uv run by-gamedev-registry ingest-people \
  research/batch_people_01_candidates.json \
  --database data/registry.sqlite

uv run by-gamedev-registry ingest-contacts \
  research/batch_contacts_01_candidates.json \
  --database data/registry.sqlite
```

Экспорт и QA:

```bash
uv run by-gamedev-registry export \
  --database data/registry.sqlite \
  --output exports/candidates

uv run by-gamedev-registry export \
  --database data/registry.sqlite \
  --output exports/verified \
  --verified-only

uv run by-gamedev-registry qa \
  --database data/registry.sqlite \
  --manual-reviews research/reviews/manual_level_a_sample_01.json \
  --output reports/qa.json \
  --trace traces/workflow.jsonl \
  --strict
```

Для текущего реестра `qa --strict` возвращает код `0`. При регрессии любого
критерия команда возвращает ненулевой код.

Проверка неизменности локальной трассы:

```bash
uv run by-gamedev-registry trace-verify traces/workflow.jsonl
```

## Текущее состояние данных

Рабочая база содержит 58 компаний-кандидатов, 156 игр, 90 специалистов, 297
связей, 68 публичных деловых каналов, 898 claims и 628 источников.
Подтверждённый экспорт содержит 40 компаний A, 75 игр A, 75 специалистов A,
109 публикуемых связей, 25 публичных деловых каналов, 498 claims и 447
источников. Контактное покрытие приоритетных компаний — 25/37 (67,6%), ручная
точность — 30/30, независимая перепроверка — 38/324 (11,7%), противоречия —
15/15. Все строгие критерии выполнены; точные метрики находятся в
`reports/qa.json`.

## Агентная конфигурация без запуска API

Менеджер остаётся владельцем итогового результата; три специалиста доступны
ему как ограниченные tools, handoffs отключены. Получить только JSON payload,
ничего не отправляя:

```bash
uv run by-gamedev-registry agents-payload \
  --task "Проверить одну компанию и связанные игры" \
  --output reports/agents-payload.example.json
```

Конфигурация находится в `config/agents.toml`, промпты — в `prompts/`, строгая
схема ответа — в `schemas/agent_batch.schema.json`. Сетевой запуск намеренно не
включён в CLI.

## Основные артефакты

- `data/registry.sqlite` — локальная SQLite-база;
- `data/batch_01_candidate_bundle.json` — строгий импортированный bundle;
- `exports/candidates/` — рабочие JSON/CSV;
- `exports/verified/` — только подтверждённые A-записи;
- `reports/qa.json` — измеримые критерии приёмки;
- `research/` — сырые пакеты, не являющиеся публикацией;
- `docs/` — методология, privacy policy, словарь и архитектура.

Человекочитаемые результаты:

- `site/` — интерактивный каталог, развёрнутый на Vercel;
- `artifacts/by-gamedev-registry.xlsx` — Excel-книга с фильтрами и источниками;
- `artifacts/by-gamedev-registry-report.pdf` — 23-страничный итоговый отчёт;
- `artifacts/by-gamedev-registry.sqlite` — публичный SQLite-снимок уровня A;
- `artifacts/manifest.json` — размеры и SHA-256 итоговых файлов.

Повторная сборка публичных артефактов:

```bash
uv run python scripts/build_pdf_report.py --root .
uv run python scripts/build_public_artifacts.py --root .
```

Excel-книга уже включена в репозиторий. Её генератор
`scripts/build_workbook.mjs` использует поставляемый вместе с Codex runtime
`@oai/artifact-tool` и поэтому запускается в настроенном Codex workspace.

Пошаговое независимое ревью и безопасное повышение claims описаны в
`docs/review-workflow.md`.

Не добавляйте `.env`, API-ключи, утечки, data brokers, угаданные контакты или
непубличные персональные данные.
