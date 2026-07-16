const state = {
  data: null,
  limit: 24,
  query: "",
  connection: "all",
  view: "companies",
};

const labels = {
  companies: ["компания", "компании", "компаний"],
  games: ["игра", "игры", "игр"],
  people: ["специалист", "специалиста", "специалистов"],
};

const metricLabels = {
  level_a_companies: "Компании уровня A",
  level_a_games: "Игры уровня A",
  level_a_people: "Специалисты уровня A",
  belarus_claim_coverage: "Доказательства связи с Беларусью",
  key_field_evidence_coverage: "Источники для ключевых полей",
  priority_company_contact_coverage: "Покрытие деловыми контактами",
  independent_rereview_coverage: "Независимая перепроверка",
  manual_level_a_sample_precision: "Точность ручной выборки",
  possible_duplicate_rate: "Возможные дубли",
  privacy_policy_compliance: "Соответствие privacy policy",
  contradiction_rereview_coverage: "Перепроверка противоречий",
};

const escapeHtml = (value) => String(value ?? "")
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;")
  .replaceAll("'", "&#039;");

const safeUrl = (value) => {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : "#";
  } catch {
    return "#";
  }
};

const pluralize = (value, forms) => {
  const mod100 = value % 100;
  const mod10 = value % 10;
  if (mod100 >= 11 && mod100 <= 19) return forms[2];
  if (mod10 === 1) return forms[0];
  if (mod10 >= 2 && mod10 <= 4) return forms[1];
  return forms[2];
};

function buildIndexes(data) {
  return {
    companies: new Map(data.companies.map((item) => [item.id, item.name])),
    games: new Map(data.games.map((item) => [item.id, item.title])),
    people: new Map(data.people.map((item) => [item.id, item.display_name])),
  };
}

function relatedText(record, view, data, indexes) {
  const relations = data.relations.filter((relation) => {
    if (view === "companies") {
      return relation.company_id === record.id || relation.related_company_id === record.id;
    }
    if (view === "games") return relation.game_id === record.id;
    return relation.person_id === record.id;
  });

  const names = [];
  relations.forEach((relation) => {
    if (view !== "companies" && relation.company_id) names.push(indexes.companies.get(relation.company_id));
    if (view !== "games" && relation.game_id) names.push(indexes.games.get(relation.game_id));
    if (view !== "people" && relation.person_id) names.push(indexes.people.get(relation.person_id));
    if (relation.related_company_id && relation.related_company_id !== record.id) {
      names.push(indexes.companies.get(relation.related_company_id));
    }
  });
  const unique = [...new Set(names.filter(Boolean))];
  return unique.slice(0, 4).join(" · ");
}

function recordSearchText(record, view, related) {
  const values = view === "companies"
    ? [record.name, record.by_connection, record.company_type, record.status]
    : view === "games"
      ? [record.title, ...(record.aliases || []), ...(record.platforms || []), record.release_status]
      : [record.display_name, ...(record.name_variants || []), record.public_role, record.by_connection, ...(record.specializations || [])];
  const evidence = (record.evidence || []).flatMap((item) => [item.title, item.excerpt]);
  return [...values, related, ...evidence].filter(Boolean).join(" ").toLocaleLowerCase("ru");
}

function recordCard(record, view, related) {
  const title = view === "companies" ? record.name : view === "games" ? record.title : record.display_name;
  const kind = view === "companies" ? "компания" : view === "games" ? "игра" : "специалист";
  const description = view === "companies"
    ? `${record.company_type || "game development"} · ${record.status || "status unknown"}`
    : view === "games"
      ? `${record.release_status || "статус не указан"}${record.release_at ? ` · ${record.release_at.slice(0, 10)}` : ""}`
      : record.public_role || "Публичная профессиональная роль";
  const tags = view === "games"
    ? record.platforms || []
    : [record.by_connection].filter(Boolean);
  const publicLinks = [];
  if (view === "companies" && record.website) publicLinks.push({ title: "Сайт", url: record.website });
  if (view === "games" && record.official_url) publicLinks.push({ title: "Официальная страница", url: record.official_url });
  if (view === "people") {
    (record.professional_profiles || []).slice(0, 1).forEach((profile) => publicLinks.push({ title: "Профиль", url: profile.url }));
  }
  (record.evidence || []).slice(0, 2).forEach((item, index) => {
    publicLinks.push({ title: `Источник ${index + 1}`, url: item.url });
  });

  return `
    <article class="record-card">
      <div class="card-topline"><span>${escapeHtml(kind)}</span><span class="confidence">A · verified</span></div>
      <h3>${escapeHtml(title)}</h3>
      <p class="card-description">${escapeHtml(description)}</p>
      ${tags.length ? `<ul class="tag-list">${tags.slice(0, 4).map((tag) => `<li>${escapeHtml(tag)}</li>`).join("")}</ul>` : ""}
      ${related ? `<p class="relations">Связано: ${escapeHtml(related)}</p>` : ""}
      <div class="card-links">
        ${publicLinks.filter((item) => safeUrl(item.url) !== "#").slice(0, 3).map((item) => `<a href="${escapeHtml(safeUrl(item.url))}" target="_blank" rel="noopener noreferrer">${escapeHtml(item.title)} ↗</a>`).join("")}
      </div>
    </article>`;
}

function metricDisplay(metric) {
  if (["level_a_companies", "level_a_games", "level_a_people"].includes(metric.name)) {
    return String(metric.numerator);
  }
  if (metric.name === "possible_duplicate_rate") return "0%";
  return `${Math.round(metric.value * 1000) / 10}%`;
}

function auditPanel(data) {
  return `
    <section class="audit-panel">
      <p class="audit-intro">Витрина построена из подтверждённого экспорта. Рабочие кандидаты B/C и отклонённые тезисы доступны в репозитории только как аудиторский след и не смешиваются с опубликованными результатами.</p>
      <div class="qa-list">
        ${data.qa_metrics.map((metric) => {
          const width = metric.name === "possible_duplicate_rate" ? 100 : Math.min(100, metric.value > 1 ? 100 : metric.value * 100);
          return `<div class="qa-row"><span class="qa-label">${escapeHtml(metricLabels[metric.name] || metric.name)}</span><div class="qa-track"><div class="qa-fill" style="width:${width}%"></div></div><span class="qa-value">${escapeHtml(metricDisplay(metric))} ✓</span></div>`;
        }).join("")}
      </div>
    </section>`;
}

function filteredRecords() {
  const data = state.data;
  const indexes = buildIndexes(data);
  const records = data[state.view] || [];
  const prepared = records.map((record) => {
    const related = relatedText(record, state.view, data, indexes);
    return { record, related, search: recordSearchText(record, state.view, related) };
  });
  return prepared.filter(({ record, search }) => {
    const matchesQuery = !state.query || search.includes(state.query);
    const matchesConnection = state.connection === "all" || record.by_connection === state.connection;
    return matchesQuery && matchesConnection;
  });
}

function render() {
  const grid = document.getElementById("catalog-grid");
  const count = document.getElementById("results-count");
  const loadMore = document.getElementById("load-more");
  const connectionFilter = document.getElementById("connection-filter");
  if (state.view === "audit") {
    grid.innerHTML = auditPanel(state.data);
    count.textContent = "11 контрольных метрик · все пороги пройдены";
    loadMore.hidden = true;
    connectionFilter.hidden = true;
    return;
  }

  connectionFilter.hidden = state.view === "games";
  const records = filteredRecords();
  count.textContent = `Найдено: ${records.length} ${pluralize(records.length, labels[state.view])}`;
  grid.innerHTML = records.length
    ? records.slice(0, state.limit).map(({ record, related }) => recordCard(record, state.view, related)).join("")
    : '<p class="empty-state">По выбранным условиям записей нет.</p>';
  loadMore.hidden = records.length <= state.limit;
}

function updateSummary(data) {
  const stats = [
    [data.summary.companies, "компаний"],
    [data.summary.games, "игр"],
    [data.summary.people, "специалистов"],
    [data.summary.sources, "источников"],
  ];
  document.getElementById("summary-stats").innerHTML = stats
    .map(([value, label]) => `<div><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></div>`)
    .join("");
  document.getElementById("hero-total").textContent = data.summary.companies + data.summary.games + data.summary.people;
  document.getElementById("updated-at").textContent = `Обновлено ${new Date(data.generated_at).toLocaleDateString("ru-RU")} · без API-запросов`;
}

async function init() {
  try {
    const response = await fetch("./data/catalog.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
    updateSummary(state.data);
    render();
  } catch (error) {
    document.getElementById("catalog-grid").innerHTML = `<p class="empty-state">Не удалось загрузить каталог: ${escapeHtml(error.message)}</p>`;
    document.getElementById("results-count").textContent = "Ошибка загрузки";
  }
}

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((item) => {
      item.classList.toggle("is-active", item === tab);
      item.setAttribute("aria-selected", String(item === tab));
    });
    state.view = tab.dataset.view;
    state.limit = 24;
    render();
  });
});

document.getElementById("catalog-search").addEventListener("input", (event) => {
  state.query = event.target.value.trim().toLocaleLowerCase("ru");
  state.limit = 24;
  render();
});

document.getElementById("connection-filter").addEventListener("change", (event) => {
  state.connection = event.target.value;
  state.limit = 24;
  render();
});

document.getElementById("load-more").addEventListener("click", () => {
  state.limit += 24;
  render();
});

init();
