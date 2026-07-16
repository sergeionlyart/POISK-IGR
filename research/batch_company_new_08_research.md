# Batch company new 08 — research decisions

Проверено: `2026-07-16T00:26:50Z` (UTC).

## Решение

| Сущность | `belarus_connection` | `game_development_relevance` | `current_status` | Решение |
|---|---|---|---|---|
| Slbzer | A | A | A | Включён как бренд самостоятельного разработчика |
| Octopus Games LLC | A | A | BLOCKED | Не включён |
| Juicy Games | BLOCKED | BLOCKED | BLOCKED | Не включён |
| HappyGames Studio | BLOCKED | A | A | Не включён |

Для резервной проверки выбраны Juicy Games и HappyGames Studio. Fabros не дублировался: он уже исследован в предыдущих company batches и не имел полного набора A.

Уровень A требует `primary + reliable_secondary` на разных доменах для точной сущности. Социальные профили и агрегаторы не использовались как основное доказательство.

## Slbzer — включён

В candidate JSON сущность явно описана как бренд самостоятельного разработчика Сергея Расича, а не компания или команда. Пара источников для каждого claim:

- [официальная страница Slbzer](https://slbzer.com/) — `official_company / primary`;
- [Craftsman 4 в Google Play](https://play.google.com/store/apps/details?hl=en_US&id=com.Slbazer.Craftsman4) — `store_archive / reliable_secondary`, обновлено `2026-07-10`.

  > I'm Sergey Rasich, an independent Android game developer from Belarus, known as Slbzer.

  > Craftsman 4. Slbzer. Updated on Jul 10, 2026.

Официальная страница связывает имя, бренд, Беларусь и игры; Google Play независимо показывает того же продавца-разработчика, Беларусь и актуальное обновление.

## Octopus Games LLC — `current_status` BLOCKED

Граница сущности: бренд **Octopus Games LLC** в Google Play связан с `gamedevsource.com`; карточка продавца называет юридическое имя **OKTOPUS GEIMS, OOO**. Не смешивались одноимённые компании из Кипра, США и других юрисдикций.

### Claims, прошедшие A

- Первичный сайт: [Octopus Games — mobile game developer](https://gamedevsource.com/), проверен `2026-07-16T00:26:50Z`.

  > Octopus Games is a contract game development company which produces the games for different platforms.

  > Core development team is located in HQ based in Minsk.

- Независимая store-карточка: [Fairy Merge! — Google Play](https://play.google.com/store/apps/details?hl=en_US&id=com.octopusgames.fairymerge), обновлена `2026-04-02`, проверена `2026-07-16T00:26:50Z`.

  > Fairy Merge! - Mermaid House. Octopus Games LLC. Updated on Apr 2, 2026.

  > About the developer: OKTOPUS GEIMS, OOO. Minsk Belarus.

Эта пара подтверждает минскую связь и game-development relevance на разных доменах.

### Почему статус не A

- Google Play показывает обновление игры в 2026 году и действующий publisher account.
- Официальный корпоративный сайт заканчивается `© 2014-2022 Octopus Games`; при прямой проверке TLS-сертификат не соответствует hostname.
- [корпоративный профиль Octopus Games в LinkedIn](https://www.linkedin.com/company/octopus-games) помечен `Closed`. Это supplementary-сигнал, а не достаточное доказательство прекращения.
- Актуальная официальная запись юрреестра для точного **OKTOPUS GEIMS, OOO** не найдена.

Активность store-аккаунта не доказывает действующий статус прежней contract-development компании или юридического лица. Из-за противоречия статус оставлен неизвестным.

## Juicy Games — BLOCKED

- Первичный сайт: [Juicy Games](https://www.juicygames.info/), HTTP 200, проверен `2026-07-16T00:26:50Z`.

  > Juicy Games is mobile games studio based in Minsk, Belarus.

  Сайт заявляет Minsk, game development, Hyper Evolution и Car Master 3D, но содержит незаполненный Wix-текст и не даёт датированного текущего сигнала.

- Независимые store-карточки [Hyper Evolution](https://play.google.com/store/apps/details?hl=en_US&id=com.evolution.hyper) и [Car Master 3D](https://play.google.com/store/apps/details?id=com.supergame.ohmycar) называют разработчиком/издателем **SayGames Ltd**, а не Juicy Games.

  > Hyper Evolution. SayGames Ltd. Updated on Jul 6, 2026.

Store-карточки не опровергают возможную подрядную разработку, но и не подтверждают её. Надёжного независимого exact-entity источника для Minsk, game credits или current status не найдено. Delaware **Juicy Games LLC** и одноимённый itch.io-профиль исключены как другие сущности.

## HappyGames Studio — `belarus_connection` BLOCKED

- Первичный текущий сайт: [Happy Games Studio, LLC](https://hgstudio.ru/), HTTP 200, проверен `2026-07-16T00:26:50Z`.

  > Общество с ограниченной ответственностью "ХЭППИ ГЕЙМС СТУДИО". ИНН: 7448193848.

- Независимая платформа: [developer page в Яндекс Играх](https://yandex.ru/games/developer/47753), проверена `2026-07-16T00:26:50Z`.

  > ООО "ХЭППИ ГЕЙМС СТУДИО"2. 9 игр.

Эта пара подтверждает game relevance и текущую активность точного российского юрлица/бренда. Однако официальный сайт не заявляет Беларусь. Минский офис указан лишь в [прямом ArtStation-профиле](https://happygamesstudio.artstation.com/resume), который относится к `supplementary`, поэтому первичного Belarus claim нет.

Текущий Google Play-разработчик с названием **HappyGames Studio** связан с другим продавцом из Украины и играми KEZ/ZOXOK; он исключён как одноимённая сущность и не использовался для claims.

## Безопасная перепроверка

```bash
curl --http1.1 -L --max-time 20 -A 'Mozilla/5.0' -sS https://slbzer.com/ \
  | pandoc -f html -t plain --wrap=none
curl --http1.1 -L --max-time 20 -A 'Mozilla/5.0' -sS \
  'https://play.google.com/store/apps/details?hl=en_US&id=com.Slbazer.Craftsman4' \
  | pandoc -f html -t plain --wrap=none
```

Для снятия блокировки Octopus Games нужен актуальный официальный статус **OKTOPUS GEIMS, OOO**; HappyGames Studio — первичный источник точной связи с Беларусью; Juicy Games — независимые credits и свежий статус.
