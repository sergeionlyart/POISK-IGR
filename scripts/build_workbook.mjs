import fs from "node:fs/promises";
import path from "node:path";
import process from "node:process";

import { SpreadsheetFile, Workbook } from "@oai/artifact-tool";

const ROOT = path.resolve(process.argv[2] || process.cwd());
const VERIFIED = path.join(ROOT, "exports", "verified");
const OUTPUT = path.join(ROOT, "artifacts", "by-gamedev-registry.xlsx");
const PREVIEWS = path.join(ROOT, "tmp", "workbook-previews");
const REPORT = path.join(ROOT, "reports", "workbook-verification.json");

const palette = {
  ink: "#15181B",
  lime: "#C7F000",
  line: "#D7DBD8",
  muted: "#68706B",
  paper: "#F5F7F4",
  white: "#FFFFFF",
};

const readJson = async (name) => JSON.parse(
  await fs.readFile(path.join(VERIFIED, `${name}.json`), "utf8"),
);

const stringify = (value) => {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) return value.join("; ");
  if (typeof value === "object") return JSON.stringify(value, null, 0);
  return String(value);
};

const firstEvidenceUrl = (record, claimsById) => {
  for (const claimId of record.claim_ids || []) {
    const claim = claimsById.get(claimId);
    const url = claim?.evidence?.find((item) => item.url)?.url;
    if (url) return url;
  }
  return "";
};

const applyTableStyle = (sheet, range, tableName, widths) => {
  sheet.showGridLines = false;
  sheet.freezePanes.freezeRows(1);
  const header = sheet.getRange(`${range.split(":")[0]}:${range.split(":")[1].replace(/\d+$/, "1")}`);
  header.format = {
    fill: palette.ink,
    font: { bold: true, color: palette.white },
    rowHeight: 28,
    verticalAlignment: "center",
  };
  const table = sheet.tables.add(range, true, tableName);
  table.style = "TableStyleMedium2";
  table.showBandedRows = true;
  table.showFilterButton = true;
  widths.forEach(([columns, width]) => {
    sheet.getRange(columns).format.columnWidth = width;
  });
  sheet.getUsedRange().format.verticalAlignment = "top";
  sheet.getUsedRange().format.wrapText = true;
};

const writeTable = (sheet, headers, rows, tableName, widths) => {
  const matrix = [headers, ...rows];
  const range = sheet.getRangeByIndexes(0, 0, matrix.length, headers.length);
  range.values = matrix;
  applyTableStyle(sheet, range.address, tableName, widths);
};

const addSummary = (sheet, qaMetrics) => {
  sheet.showGridLines = false;
  sheet.getRange("A1:H2").format.fill = palette.ink;
  sheet.getRange("A1").values = [["BY GameDev Registry"]];
  sheet.getRange("A1").format = {
    font: { bold: true, color: palette.white, size: 24 },
    rowHeight: 38,
  };
  sheet.getRange("A2").values = [[
    "Проверяемый OSINT-каталог. Публикуются только записи уровня A.",
  ]];
  sheet.getRange("A2").format = {
    font: { color: "#C9CECA", size: 11 },
    rowHeight: 26,
  };
  sheet.getRange("A4:B8").values = [
    ["Показатель", "Значение"],
    ["Компании", null],
    ["Игры", null],
    ["Специалисты", null],
    ["Источники", null],
  ];
  sheet.getRange("B5:B8").formulas = [
    ["=COUNTA('Companies'!A2:A41)"],
    ["=COUNTA('Games'!A2:A76)"],
    ["=COUNTA('People'!A2:A76)"],
    ["=COUNTA('Sources'!A2:A448)"],
  ];
  sheet.getRange("A4:B4").format = {
    fill: palette.lime,
    font: { bold: true, color: palette.ink },
  };
  sheet.getRange("A5:B8").format = {
    fill: palette.paper,
    borders: { preset: "inside", style: "thin", color: palette.line },
  };
  sheet.getRange("B5:B8").format = {
    font: { bold: true, color: palette.ink, size: 16 },
    numberFormat: "#,##0",
  };
  sheet.getRange("A10:D10").values = [[
    "QA-метрика",
    "Результат",
    "Порог",
    "Статус",
  ]];
  const qaRows = qaMetrics.map((metric) => [
    metric.name,
    metric.name.startsWith("level_a_") ? metric.numerator : metric.value,
    metric.threshold,
    metric.passed ? "PASS" : "FAIL",
  ]);
  sheet.getRangeByIndexes(10, 0, qaRows.length, 4).values = qaRows;
  const qaEnd = 10 + qaRows.length;
  sheet.getRange(`B14:B${qaEnd}`).format.numberFormat = "0.0%";
  sheet.getRange(`A10:D${qaEnd}`).format.borders = {
    preset: "inside",
    style: "thin",
    color: palette.line,
  };
  sheet.getRange("A10:D10").format = {
    fill: palette.ink,
    font: { bold: true, color: palette.white },
  };
  sheet.getRange(`D11:D${qaEnd}`).conditionalFormats.addCustom(
    '=D11="PASS"',
    { fill: "#E8F5BD", font: { bold: true, color: "#3B4D00" } },
  );
  sheet.getRange("A:A").format.columnWidth = 38;
  sheet.getRange("B:B").format.columnWidth = 16;
  sheet.getRange("C:C").format.columnWidth = 29;
  sheet.getRange("D:D").format.columnWidth = 14;
  sheet.getRange("F:H").format.columnWidth = 14;
  const chart = sheet.charts.add("bar", sheet.getRange("A4:B8"));
  chart.title = "Состав подтверждённого каталога (количество)";
  chart.hasLegend = false;
  chart.yAxis = { numberFormatCode: "#,##0" };
  chart.setPosition("F4", "N18");
  return sheet;
};

const buildWorkbook = async () => {
  const [companies, games, people, relations, contacts, claims, sources, qa] = await Promise.all([
    readJson("companies"),
    readJson("games"),
    readJson("people"),
    readJson("relations"),
    readJson("contacts"),
    readJson("claims"),
    readJson("sources"),
    JSON.parse(await fs.readFile(path.join(ROOT, "reports", "qa.json"), "utf8")),
  ]);
  const workbook = Workbook.create();
  const claimsById = new Map(claims.map((item) => [item.id, item]));
  const companiesById = new Map(companies.map((item) => [item.id, item.name]));
  const gamesById = new Map(games.map((item) => [item.id, item.title]));
  const peopleById = new Map(people.map((item) => [item.id, item.display_name]));
  const summarySheet = workbook.worksheets.add("Summary");
  const companySheet = workbook.worksheets.add("Companies");
  const gameSheet = workbook.worksheets.add("Games");
  const peopleSheet = workbook.worksheets.add("People");
  const relationSheet = workbook.worksheets.add("Relations");
  const contactSheet = workbook.worksheets.add("Contacts");
  const sourceSheet = workbook.worksheets.add("Sources");
  const claimSheet = workbook.worksheets.add("Claims");
  const methodSheet = workbook.worksheets.add("Methodology");

  addSummary(summarySheet, qa.metrics);

  writeTable(
    companySheet,
    ["ID", "Название", "Алиасы", "Тип", "Статус", "Связь с Беларусью", "Текущая география", "Историческая география", "Сайт", "Уверенность", "Источник"],
    companies.map((item) => [
      item.id,
      item.name,
      stringify(item.aliases),
      item.company_type,
      item.status,
      item.by_connection,
      stringify(item.current_geographies),
      stringify(item.historical_geographies),
      item.website || "",
      item.confidence,
      firstEvidenceUrl(item, claimsById),
    ]),
    "CompaniesTable",
    [["A:A", 28], ["B:B", 28], ["C:C", 27], ["D:F", 20], ["G:H", 24], ["I:I", 36], ["J:J", 13], ["K:K", 48]],
  );

  writeTable(
    gameSheet,
    ["ID", "Название", "Алиасы", "Платформы", "Статус релиза", "Дата релиза", "Store IDs", "Официальный URL", "Уверенность", "Источник"],
    games.map((item) => [
      item.id,
      item.title,
      stringify(item.aliases),
      stringify(item.platforms),
      item.release_status || "",
      item.release_at || "",
      stringify(item.store_ids),
      item.official_url || "",
      item.confidence,
      firstEvidenceUrl(item, claimsById),
    ]),
    "GamesTable",
    [["A:A", 28], ["B:B", 32], ["C:C", 25], ["D:G", 20], ["H:H", 48], ["I:I", 13], ["J:J", 48]],
  );
  gameSheet.getRange(`F2:F${games.length + 1}`).format.numberFormat = "yyyy-mm-dd";

  writeTable(
    peopleSheet,
    ["ID", "Имя", "Варианты имени", "Связь с Беларусью", "Публичная роль", "Специализации", "Профили", "Уверенность", "Источник"],
    people.map((item) => [
      item.id,
      item.display_name,
      stringify(item.name_variants),
      item.by_connection,
      item.public_role || "",
      stringify(item.specializations),
      (item.professional_profiles || []).map((profile) => profile.url).join("; "),
      item.confidence,
      firstEvidenceUrl(item, claimsById),
    ]),
    "PeopleTable",
    [["A:A", 28], ["B:B", 28], ["C:D", 26], ["E:E", 48], ["F:F", 24], ["G:G", 48], ["H:H", 13], ["I:I", 48]],
  );

  writeTable(
    relationSheet,
    ["ID", "Тип связи", "Компания", "Игра", "Специалист", "Связанная компания", "Роль", "Начало", "Окончание", "Уверенность"],
    relations.map((item) => [
      item.id,
      item.relation_type,
      companiesById.get(item.company_id) || item.company_id || "",
      gamesById.get(item.game_id) || item.game_id || "",
      peopleById.get(item.person_id) || item.person_id || "",
      companiesById.get(item.related_company_id) || item.related_company_id || "",
      item.role || "",
      item.started_at || "",
      item.ended_at || "",
      item.confidence,
    ]),
    "RelationsTable",
    [["A:A", 28], ["B:B", 21], ["C:F", 28], ["G:G", 45], ["H:I", 16], ["J:J", 13]],
  );

  writeTable(
    contactSheet,
    ["ID", "Компания", "Специалист", "Канал", "Значение", "Деловое назначение", "Проверено", "Do not contact", "Уверенность", "URL источника"],
    contacts.map((item) => [
      item.id,
      companiesById.get(item.company_id) || "",
      peopleById.get(item.person_id) || "",
      item.channel_type,
      item.value,
      item.business_purpose || "",
      item.verified_at || "",
      item.do_not_contact ? "yes" : "no",
      item.confidence,
      item.source_url || "",
    ]),
    "ContactsTable",
    [["A:A", 28], ["B:C", 28], ["D:D", 24], ["E:E", 46], ["F:F", 42], ["G:G", 21], ["H:I", 16], ["J:J", 48]],
  );
  contactSheet.getRange(`G2:G${contacts.length + 1}`).format.numberFormat = "yyyy-mm-dd";

  writeTable(
    sourceSheet,
    ["ID", "Заголовок", "URL", "Тип", "Надёжность", "Издатель", "Опубликовано", "Доступ"],
    sources.map((item) => [
      item.id,
      item.title,
      item.url,
      item.source_type || "",
      item.reliability || "",
      item.publisher || "",
      item.published_at || "",
      item.accessed_at || "",
    ]),
    "SourcesTable",
    [["A:A", 28], ["B:B", 52], ["C:C", 58], ["D:E", 23], ["F:F", 25], ["G:H", 21]],
  );
  sourceSheet.getRange(`G2:H${sources.length + 1}`).format.numberFormat = "yyyy-mm-dd";

  writeTable(
    claimSheet,
    ["ID", "Тип субъекта", "ID субъекта", "Тип тезиса", "Предикат", "Тезис", "Уверенность", "Статус", "Первый источник", "Фрагмент"],
    claims.map((item) => [
      item.id,
      item.subject_type,
      item.subject_id,
      item.claim_type,
      item.predicate || "",
      item.statement,
      item.confidence,
      item.status,
      item.evidence?.[0]?.url || "",
      item.evidence?.[0]?.excerpt || "",
    ]),
    "ClaimsTable",
    [["A:A", 32], ["B:E", 22], ["F:F", 58], ["G:H", 14], ["I:I", 58], ["J:J", 60]],
  );

  methodSheet.showGridLines = false;
  methodSheet.getRange("A1:F1").format.fill = palette.ink;
  methodSheet.getRange("A1").values = [["Методология и ограничения"]];
  methodSheet.getRange("A1").format = { font: { bold: true, color: palette.white, size: 22 }, rowHeight: 38 };
  const methodRows = [
    ["Объект", "Компании, игры и специалисты с доказанной связью с Беларусью и game development."],
    ["Уровень A", "Первичный источник и независимое подтверждение. Только этот уровень публикуется в каталоге."],
    ["Уровни B/C", "Хранятся в рабочей очереди и не смешиваются с подтверждённой витриной."],
    ["Запрещённые выводы", "Происхождение не определяется по фамилии, языку, внешности, работодателю или домену .by."],
    ["Контакты", "Только публичные деловые каналы. Непубличные адреса, утечки и угаданные email исключены."],
    ["Трассируемость", "Каждый тезис имеет URL, дату доступа и короткий подтверждающий фрагмент."],
    ["Повторяемость", "SQLite, JSON и CSV позволяют повторно проверить выборку и связи."],
    ["Источник данных", "exports/verified, сформированный строгим локальным QA без API-запросов."],
  ];
  methodSheet.getRange("A3:B10").values = methodRows;
  methodSheet.getRange("A3:A10").format = { fill: palette.lime, font: { bold: true, color: palette.ink } };
  methodSheet.getRange("B3:B10").format = { fill: palette.paper, wrapText: true };
  methodSheet.getRange("A3:B10").format.borders = { preset: "inside", style: "thin", color: palette.line };
  methodSheet.getRange("A:A").format.columnWidth = 28;
  methodSheet.getRange("B:B").format.columnWidth = 94;
  methodSheet.getRange("A3:B10").format.rowHeight = 44;
  methodSheet.getRange("A12:B14").values = [
    ["Документ", "Путь"],
    ["Полная методология", "docs/methodology.md"],
    ["Privacy policy", "docs/privacy.md"],
  ];
  methodSheet.getRange("A12:B12").format = { fill: palette.ink, font: { bold: true, color: palette.white } };

  await fs.mkdir(path.dirname(OUTPUT), { recursive: true });
  await fs.mkdir(PREVIEWS, { recursive: true });
  const previewRanges = {
    Summary: "A1:N22",
    Companies: "A1:K18",
    Games: "A1:J18",
    People: "A1:I18",
    Relations: "A1:J18",
    Contacts: "A1:J18",
    Sources: "A1:H18",
    Claims: "A1:J18",
    Methodology: "A1:B14",
  };
  for (const [sheetName, range] of Object.entries(previewRanges)) {
    const preview = await workbook.render({ sheetName, range, scale: 1, format: "png" });
    await fs.writeFile(
      path.join(PREVIEWS, `${sheetName.toLowerCase()}.png`),
      new Uint8Array(await preview.arrayBuffer()),
    );
  }
  const sheetsInspection = await workbook.inspect({
    kind: "sheet",
    include: "id,name",
    maxChars: 4000,
  });
  const summaryInspection = await workbook.inspect({
    kind: "table",
    range: "Summary!A1:D22",
    include: "values,formulas",
    maxChars: 6000,
    tableMaxRows: 22,
    tableMaxCols: 4,
  });
  const errors = await workbook.inspect({
    kind: "match",
    searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
    options: { useRegex: true, maxResults: 300 },
    summary: "final formula error scan",
  });
  const output = await SpreadsheetFile.exportXlsx(workbook);
  await output.save(OUTPUT);
  await fs.writeFile(
    REPORT,
    JSON.stringify(
      {
        inspection: [sheetsInspection.ndjson, summaryInspection.ndjson],
        formulaErrors: errors.ndjson,
        previews: Object.keys(previewRanges),
      },
      null,
      2,
    ),
  );
  await fs.unlink(`${OUTPUT}.inspect.ndjson`).catch((error) => {
    if (error.code !== "ENOENT") throw error;
  });
};

await buildWorkbook();
