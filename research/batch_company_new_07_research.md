# Batch company new 07 — research fallback

Проверено: `2026-07-16T00:16:37Z` (UTC).

## Решение

`batch_company_new_07_candidates.json` не создан. Ни у одного кандидата все три обязательных company claims не подтверждены на уровне A для одной и той же сущности.

Уровень A в проекте требует как минимум один `primary` и один `reliable_secondary` источник на разных доменах. Источники должны подтверждать точную сущность, а не только одноимённый бренд.

| Кандидат | `belarus_connection` | `game_development_relevance` | `current_status` | Итог |
|---|---|---|---|---|
| AlexPlay LLC | BLOCKED | A, исторически | BLOCKED | Не включать |
| IgroTek | A | A | BLOCKED | Не включать |

## AlexPlay LLC

Граница сущности: проверялось точное название **AlexPlay LLC**. Данные об **ALEXPLAY FZCO**, физическом лице-продавце или бренде AlexPlay без доказанной связи с LLC не переносились на LLC.

### `belarus_connection` — BLOCKED

- Прямой профиль компании на Behance: [AlexPlay LLC — About](https://www.behance.net/alexplay/info). Дата публикации не указана; профиль сообщает `Member Since: November 16, 2016`; проверен `2026-07-16T00:16:37Z`.

  > AlexPlay LLC

  > Minsk, Belarus

  > The developer of mobile games from Minsk.

  Это точное совпадение названия и географии, но тип `official_company_social` является лишь `supplementary`, а не `primary`.

- Независимый игровой источник: [RBK Games, «Стали известны победители конкурса DevGAMM Awards Fall 2021»](https://rbkgames.com/news/stali-izvestny-pobediteli-konkursa-devgamm-awards-fall-2021/), опубликован `2021-11-29`, проверен `2026-07-16T00:16:37Z`.

  > Лучшая мобильная игра (Best Mobile Game) — Trash Tycoon от белорусской компании AlexPlay.

  Источник подтверждает белорусскую связь бренда AlexPlay, но не юридическую форму LLC. Принятой первичной связи «AlexPlay LLC → Belarus» нет, поэтому уровень A не достигнут.

### `game_development_relevance` — A, исторически

- Первичный официальный реестр: [Australian Classification — Idle Miner Simulator](https://www.classification.gov.au/titles/idle-miner-simulator-tap-tap-bitcoin-tycoon), дата классификации `2019-09-04`, проверен `2026-07-16T00:16:37Z`.

  > Category: Computer Games.

  > Publisher: Alexplay LLC.

  > Production company: Alexplay LLC.

- Независимая платформа распространения: [Apple App Store — Trash Tycoon: Mining Clicker](https://apps.apple.com/ec/app/trash-tycoon-mining-clicker/id1525138431), страница показывает версию `0.10.1` с датой `01/03/2025`; проверена `2026-07-16T00:16:37Z`.

  > Categoría: Simulación.

  > Copyright: © 2020 AlexPlay LLC.

Оба источника называют точное LLC и независимо связывают его с компьютерной/мобильной игрой; домены различаются.

### `current_status` — BLOCKED

- Текущий официальный сайт: [alexplay.net](https://alexplay.net/), дата публикации не указана, проверен `2026-07-16T00:16:37Z`; HTTP 200.

  > About ALEXPLAY FZCO

  > ALEXPLAY FZCO develops mobile games for devices powered by Android and iOS.

- Независимая карточка приложения: [Apple App Store — Trash Tycoon: Mining Clicker](https://apps.apple.com/ec/app/trash-tycoon-mining-clicker/id1525138431), версия `0.10.1` с датой `01/03/2025`; проверена `2026-07-16T00:16:37Z`.

  > Vendedor: Aliaksandr Prakarym.

Официальный сайт называет **ALEXPLAY FZCO**, а карточка приложения — продавца-физлицо; copyright `© 2020 AlexPlay LLC` является историческим. Без актуальной официальной записи о точном LLC и независимого подтверждения нельзя утверждать ни его действующий, ни прекращённый статус. Преемство между LLC, FZCO и продавцом не предполагается.

## IgroTek

Граница сущности: принята минская PC/console-студия с доменом `igro-tek.com`. Она не смешивалась с мобильным издателем **Igrotek Studio** в Google Play или одноимённой австралийской AI-компанией.

### `belarus_connection` — A

- Первичный источник: [официальный сайт IgroTek](https://www.igro-tek.com/), дата публикации не указана, проверен `2026-07-16T00:16:37Z`; HTTP 200.

  > IgroTek is a Belarusian game development Studio.

- Независимый отраслевой источник: [WN Hub, “Mail.Ru Group opens game development studio in Minsk”](https://wnhub.io/news/other/item-14115), опубликован `2018-04-16`, проверен `2026-07-16T00:16:37Z`.

  > Mail.Ru The Group has launched a game project development center “Igro Tek” in the capital of Belarus.

Официальный домен и независимое отраслевое издание согласованно связывают ту же игровую студию с Беларусью и Минском.

### `game_development_relevance` — A

- Первичный источник: [официальный сайт IgroTek](https://www.igro-tek.com/), проверен `2026-07-16T00:16:37Z`.

  > one of the largest segments of the gaming market - the market of PC games and consoles.

- Независимый отраслевой источник: [WN Hub](https://wnhub.io/news/other/item-14115), опубликован `2018-04-16`, проверен `2026-07-16T00:16:37Z`.

  > new employees will have to work in the CryEngine game engine, on which Armata was developed.

Источники независимо подтверждают разработку игр для PC/консолей и работу с игровым движком.

### `current_status` — BLOCKED

- Первичный текущий сигнал: [официальный сайт IgroTek](https://www.igro-tek.com/), проверен `2026-07-16T00:16:37Z`; HTTP 200.

  > © 2026 IgroTek. All rights reserved.

Сайт доступен, содержит описание действующей команды и вакансий, но это один первичный self-published источник. WN Hub относится к 2018 году и подтверждает запуск/историю, а не текущий статус в 2026 году. Недавнего независимого `reliable_secondary` источника для текущего статуса не найдено, поэтому уровень A не достигнут.

## Отклонённые источники и контроль одноимённости

- [InGameJob — IgroTek](https://ru.ingamejob.com/ru/company/igrotek): агрегатор вакансий; не используется как основное доказательство.
- [Glassdoor — IgroTek](https://www.glassdoor.com/Overview/Working-at-IgroTek-EI_IE3414501.11%2C18.htm): агрегатор пользовательских данных; не используется как основное доказательство.
- LinkedIn-публикации IgroTek: self-published social content; не заменяют независимый источник текущего статуса.
- [Google Play — Igrotek Studio](https://play.google.com/store/apps/developer?hl=en&id=Igrotek+Studio): нет доказанной связи с доменом `igro-tek.com`, минским PC/console-профилем или проверяемой сущностью IgroTek; источник исключён как одноимённый.
- AppBrain, AndroidRank, карты и каталоги компаний исключены как брокеры/агрегаторы и не использованы для оценки A.

## Воспроизводимость

Извлечь тексты первичных сайтов без API-запросов:

```bash
curl --http1.1 -L --max-time 20 -A 'Mozilla/5.0' -sS https://alexplay.net/ \
  | pandoc -f html -t plain --wrap=none
curl --http1.1 -L --max-time 20 -A 'Mozilla/5.0' -sS https://www.igro-tek.com/ \
  | pandoc -f html -t plain --wrap=none
```

Безопасный следующий шаг для снятия блокировки: найти актуальную запись официального юрреестра для точного **AlexPlay LLC** и свежую независимую отраслевую публикацию о текущей работе **IgroTek**. До этого обе сущности следует оставить вне candidate JSON.
