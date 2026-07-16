# Research staging

Файлы `batch_*_candidates.json` — сырые исследовательские пакеты. Они не
являются подтверждённым реестром и не должны публиковаться напрямую.

Правила:

- хранить точный URL, дату доступа и короткую выдержку до 25 слов;
- поисковый сниппет использовать только для discovery, не как evidence;
- A требует первичный и независимый надёжный вторичный источник с разных
  доменов, прямо подтверждающие один exact claim;
- не использовать data brokers, утечки, обход доступа/ToS/robots, угаданные
  адреса, личные телефоны, домашние адреса и private messaging handles;
- личности не объединять автоматически по имени, языку или работодателю.

Безопасный импорт всегда создаёт C/pending:

```bash
uv run by-gamedev-registry ingest-candidates \
  research/batch_01_candidates.json \
  --database data/registry.sqlite
```

Повышение до A возможно только после нормализации всех обязательных claims,
идентифицированного первого reviewer и независимой проверки выборки.

Пакеты людей импортируются и проверяются отдельно:

```bash
uv run by-gamedev-registry ingest-people \
  research/batch_people_01_candidates.json \
  --database data/registry.sqlite

uv run by-gamedev-registry review-people \
  research/batch_people_01_candidates.json \
  research/reviews/batch_people_01_review.json \
  --database data/registry.sqlite

uv run by-gamedev-registry review-people-relations \
  research/batch_people_01_candidates.json \
  research/reviews/batch_people_01_relations_review.json \
  --database data/registry.sqlite
```

Пакеты игр и публичных корпоративных каналов также всегда сначала попадают в
C/pending:

```bash
uv run by-gamedev-registry ingest-games \
  research/batch_games_01_candidates.json \
  --database data/registry.sqlite

uv run by-gamedev-registry review-games \
  research/batch_games_01_candidates.json \
  research/reviews/batch_games_01_review.json \
  --database data/registry.sqlite

uv run by-gamedev-registry ingest-contacts \
  research/batch_contacts_01_candidates.json \
  --database data/registry.sqlite

uv run by-gamedev-registry review-contacts \
  research/batch_contacts_01_candidates.json \
  research/reviews/batch_contacts_01_review.json \
  --database data/registry.sqlite
```
