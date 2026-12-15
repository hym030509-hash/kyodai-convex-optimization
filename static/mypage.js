"use strict";

const byId = id => document.getElementById(id);
const dashboard = byId("dashboard");
const statusLine = byId("status");
const errorLine = byId("error");
const retry = byId("retry");
const numberFormat = new Intl.NumberFormat("ja-JP", { maximumFractionDigits: 1 });
const numberText = value => numberFormat.format(value);
const dateFormat = new Intl.DateTimeFormat("ja-JP", {
    timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});
let state = null;
let busy = false;
let reviewOffset = 0;

function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
}

function count(value) {
    return Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

function percent(value) {
    return typeof value === "number" && Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : 0;
}

function parseRecordDate(value) {
    if (typeof value !== "string") return null;
    let iso = value.trim().replace(" ", "T");
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(iso)) return null;
    if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso)) iso += "Z";
    const date = new Date(iso);
    return Number.isFinite(date.getTime()) ? date : null;
}

function dateDisplay(value) {
    const date = parseRecordDate(value);
    if (!date) return null;
    const time = node("time", dateFormat.format(date));
    time.dateTime = date.toISOString();
    time.title = "日本時間";
    return time;
}

function appendProgress(container, label, solved, total, rate) {
    const progress = node("progress");
    progress.max = 100;
    progress.value = percent(rate);
    progress.setAttribute("aria-label", label);
    const description = node(
        "p", `${numberText(count(solved))} / ${numberText(count(total))} 問（${numberText(progress.value)}%）`,
        "progress-description"
    );
    container.append(progress, description);
}

function renderEntries(container, entries, isMistake, filtered) {
    container.replaceChildren();
    if (entries.length === 0) {
        container.append(node("p", filtered ? "絞り込み条件に一致する記録はありません。" : isMistake ? "保存した問題はありません。" : "解答済みの問題はまだありません。", "empty-box"));
        return;
    }
    const list = node("ul", undefined, "study-list");
    entries.forEach((entry, index) => {
        const id = String(entry.problem_id);
        const row = node("li");
        const body = node("div");
        const link = entry.year === null || entry.year === undefined ? node("strong", id) : linkTo("/problem/" + encodeURIComponent(id), id, "record-link");
        const detail = node("span", undefined, "entry-meta");
        const time = dateDisplay(entry.created_at);
        if (entry.year !== null && entry.year !== undefined && entry.year !== "") detail.append(`${entry.year}年度`);
        if (time) {
            if (detail.textContent) detail.append(" ・ ");
            detail.append(isMistake ? "保存：" : "解答：", time, "（日本時間）");
        }
        if (!detail.textContent) detail.textContent = isMistake ? "保存日時なし" : "解答日時なし";
        body.append(link, detail);
        row.append(body);
        if (isMistake) {
            const button = node("button", "一覧から外す", "study-button remove-mistake");
            button.type = "button";
            button.disabled = busy;
            button.setAttribute("aria-label", id + " を間違いノートから外す");
            button.addEventListener("click", () => removeMistake(id, index, button));
            row.append(button);
        }
        list.append(row);
    });
    container.append(list);
}

const dayMillis = 86400000;
const jstOffset = 9 * 3600000;

function jstDay(date) {
    return new Date(date.getTime() + jstOffset).toISOString().slice(0, 10);
}

function renderWeek(solved) {
    const today = Date.now();
    const keys = Array.from({ length: 7 }, (_, index) => jstDay(new Date(today - (6 - index) * dayMillis)));
    const tally = new Map(keys.map(key => [key, 0]));
    for (const row of solved) {
        const date = parseRecordDate(row.created_at);
        if (!date) continue;
        const key = jstDay(date);
        if (tally.has(key)) tally.set(key, tally.get(key) + 1);
    }
    const max = Math.max(1, ...tally.values());
    const total = [...tally.values()].reduce((sum, n) => sum + n, 0);
    const active = [...tally.values()].filter(n => n > 0).length;
    byId("week-summary").textContent = `${total} 問 · ${active} 日に記録`;
    byId("week-chart").replaceChildren(...keys.map((key, i) => {
        const amount = tally.get(key);
        const day = node("li", undefined, i === 6 ? "week-today" : "");
        const label = node("time", i === 6 ? "今日" : key.slice(5).replace("-", "/"));
        label.dateTime = key;
        if (i === 6) label.title = key + "（日本時間）";
        const track = node("div", undefined, "week-track");
        const bar = node("span", undefined, "week-bar");
        bar.style.height = `${100 * amount / max}%`;
        track.setAttribute("aria-hidden", "true");
        track.append(bar);
        const value = node("span", undefined, "week-value");
        value.append(String(amount), node("span", "問", "study-sr"));
        day.append(value, track, label);
        return day;
    }));
}

function linkTo(href, label, style = "next-link") {
    const link = node("a", label, style);
    link.href = href;
    return link;
}

function nextCard(kicker, title, sub, href, action, accent = "") {
    const card = node("article", undefined, "next-card " + accent);
    const actions = node("div", undefined, "next-actions");
    actions.append(linkTo(href, action));
    card.append(node("p", kicker, "next-kicker"), node("h3", title), node("p", sub, "next-detail"), actions);
    return { card, actions };
}

function renderNext(data) {
    const { next_exam: exam, mistakes, solved, total } = data;
    const last = solved.find(x => x.year !== null && x.year !== undefined);
    // Do not recommend a deleted catalog entry from an older notebook.
    const queue = mistakes.filter(x => x.year !== null && x.year !== undefined).slice().reverse();
    const current = queue.length ? queue[reviewOffset % queue.length] : null;
    const examCard = exam
        ? nextCard("過去問", `${exam.year}年度 · ${exam.problem_id}`,
            last ? `前回の解答：${last.problem_id}。未解答の小問から再開できます。` : "新しい年度の未解答の小問から始めましょう。",
            "/problem/" + encodeURIComponent(exam.problem_id), "この問題を解く →", "next-primary")
        : nextCard("過去問", total.problems && total.problems === total.solved ? "掲載分をすべて解答済み" : "年度から過去問を選ぶ",
            "年度一覧から、問題や解答例を確認できます。", "/problems-page", "年度一覧へ →", "next-primary");
    const reviewCard = current
        ? nextCard("復習", String(current.problem_id), `間違いノート：${queue.length} 問が復習できます。`,
            "/problem/" + encodeURIComponent(current.problem_id), "この問題を復習 →", "next-review")
        : nextCard("復習", "間違いノート", "問題ページで保存すると、ここからすぐに復習できます。",
            "/problems-page", "過去問を開く →", "next-review");
    if (queue.length > 1) {
        const rotate = node("button", "別の問題", "study-button");
        rotate.type = "button";
        rotate.id = "rotate-review";
        rotate.addEventListener("click", () => {
            reviewOffset = (reviewOffset + 1) % queue.length;
            renderNext(data);
            byId("rotate-review")?.focus();
            byId("review-announcement").textContent = `復習する問題：${queue[reviewOffset].problem_id}`;
        });
        reviewCard.actions.append(rotate);
    }
    byId("next-study").replaceChildren(examCard.card, reviewCard.card);
}

function renderRecords(isMistake) {
    if (!state) return;
    const key = isMistake ? "mistake" : "solved";
    const entries = isMistake ? state.mistakes : state.solved;
    const q = byId(key + "-search").value.normalize("NFKC").toLowerCase().trim();
    const filtered = q ? entries.filter(row => `${row.problem_id} ${row.year ?? ""}`.toLowerCase().includes(q)) : entries;
    const counter = byId(key + "-count-filter");
    counter.textContent = q ? `全 ${entries.length} 件のうち ${filtered.length} 件を表示` : `${entries.length} 件`;
    renderEntries(byId(key + "-list"), filtered, isMistake, Boolean(q));
}

function renderYears(years) {
    const yearList = byId("year-progress-list");
    yearList.replaceChildren();
    const onlyIncomplete = byId("incomplete-years").checked;
    const filtered = onlyIncomplete ? years.filter(entry => entry.solved < entry.total) : years;
    if (!filtered.length) yearList.append(node("p",
        onlyIncomplete && years.length ? "未完了の年度はありません。" : "年度別の問題はまだありません。",
        "empty-box"));
    for (const entry of filtered) {
        const year = String(entry.year);
        const card = node("div", undefined, "year-progress-card");
        const link = node("a", year + "年度の問題一覧");
        link.href = "/problems-page?year=" + encodeURIComponent(year);
        card.append(link);
        appendProgress(card, year + "年度の進捗", entry.solved, entry.total, entry.rate);
        yearList.append(card);
    }
}

function render(data) {
    state = data;
    const { total, years, solved } = data;
    renderNext(data);
    renderWeek(solved);
    const progress = byId("total-progress");
    progress.replaceChildren();
    appendProgress(progress, "総合進捗", total.solved, total.problems, total.rate);
    byId("solved-count").textContent = numberText(count(total.solved)) + " 問";
    byId("mistake-count").textContent = numberText(count(total.mistakes)) + " 問";
    const moduleList = byId("module-progress-list");
    moduleList.replaceChildren();
    for (const module of data.learning || []) {
        const url = {ode:"/ode", complex:"/complex-functions", optimization:"/knowledge"}[module.module];
        if (!url) continue;
        const card = node("div", undefined, "year-progress-card module-progress-card");
        const heading = node("strong", module.title);
        const stats = node("p", `解けた ${count(module.solved)} / ${count(module.total)} 問 ・ 要復習 ${count(module.review)} 問`, "entry-meta");
        card.append(heading, stats);
        if (module.last_topic) card.append(node("p", "前回の分野：" + module.last_topic, "entry-meta"));
        const links = node("div", undefined, "quick-links");
        const next = node("a", "演習を続ける");
        next.href = url + "?mode=unseen#practice";
        const review = node("a", "要復習を解く");
        review.href = url + "?mode=review#practice";
        links.append(next, review);
        card.append(links);
        moduleList.append(card);
    }
    renderYears(years);
    renderRecords(true);
    renderRecords(false);
    dashboard.hidden = false;
}

async function request(path, options) {
    const response = await fetch(path, { cache: "no-store", ...options });
    if (response.status === 401) {
        location.assign("/login?next=%2Fmypage");
        return null;
    }
    if (!response.ok) throw new Error("Request failed: " + response.status);
    return response.json();
}

async function refresh() {
    const data = await request("/study-dashboard");
    if (data === null) return false;
    if (!data.total || !Array.isArray(data.years) || !Array.isArray(data.mistakes) || !Array.isArray(data.solved)) {
        throw new Error("Invalid study dashboard response");
    }
    render(data);
    return true;
}

async function load() {
    retry.hidden = true;
    errorLine.textContent = "";
    statusLine.textContent = "学習状況を読み込み中…";
    try {
        if (await refresh()) statusLine.textContent = "";
    } catch {
        statusLine.textContent = "";
        errorLine.textContent = "学習状況を読み込めませんでした。もう一度お試しください。";
        retry.hidden = false;
    }
}

function setRemoveButtonsDisabled(disabled) {
    byId("mistake-list").querySelectorAll(".remove-mistake").forEach(button => { button.disabled = disabled; });
}

async function removeMistake(id, index, originalButton) {
    if (busy) return;
    busy = true;
    setRemoveButtonsDisabled(true);
    errorLine.textContent = "";
    statusLine.textContent = "間違いノートを更新中…";
    let removed = false;
    let redirecting = false;
    try {
        const result = await request("/remove-mistake/" + encodeURIComponent(id), { method: "POST" });
        if (result === null) {
            redirecting = true;
            return;
        }
        if (result.success !== true) throw new Error("Removal failed");
        removed = true;
        render({
            ...state,
            total: { ...state.total, mistakes: Math.max(0, count(state.total.mistakes) - 1) },
            mistakes: state.mistakes.filter(entry => String(entry.problem_id) !== id)
        });
        if (!(await refresh())) {
            redirecting = true;
            return;
        }
        statusLine.textContent = id + " を間違いノートから外しました。";
    } catch {
        statusLine.textContent = "";
        if (removed) {
            errorLine.textContent = "問題は外しましたが、最新の学習状況を取得できませんでした。";
            retry.hidden = false;
        } else {
            errorLine.textContent = "問題を外せませんでした。もう一度お試しください。";
        }
    } finally {
        busy = false;
        if (!redirecting) {
            setRemoveButtonsDisabled(false);
            if (removed) {
                const controls = byId("mistake-list").querySelectorAll(".remove-mistake");
                (controls[Math.min(index, controls.length - 1)] || byId("mistakes-heading")).focus();
            } else {
                originalButton.focus();
            }
        }
    }
}

byId("incomplete-years").addEventListener("change", () => state && renderYears(state.years));
byId("mistake-search").addEventListener("input", () => renderRecords(true));
byId("solved-search").addEventListener("input", () => renderRecords(false));
retry.addEventListener("click", load);
window.addEventListener("pageshow", event => { if (event.persisted && !busy) load(); });
load();
