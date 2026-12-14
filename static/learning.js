(() => {
  "use strict";
  const name = document.body.dataset.module;
  if (!["ode", "complex"].includes(name)) return;
  const endpoint = "/api/learning/" + name;
  const find = id => document.getElementById(id);
  const status = find("module-status");
  const retry = find("retry-module");
  const select = find("practice-topic");
  const draw = find("draw-practice");
  const practiceStatus = find("practice-status");
  const result = find("practice-result");
  const progress = find("practice-count");
  const mode = find("practice-mode");
  const recordSummary = find("practice-record-count");
  const login = find("practice-login");
  const recordEndpoint = "/api/learning-records/" + name;
  let account = document.body.dataset.account === "yes";
  let recordData = null;
  let content, state = {}, mathQueue = Promise.resolve();
  login.href = "/login?" + new URLSearchParams({next:location.pathname + location.search + "#practice"});
  const storageKey = "learning-practice:" + name + ":1";
  try { state = JSON.parse(sessionStorage.getItem(storageKey)) || {}; } catch (_) {}
  if (typeof state !== "object" || Array.isArray(state)) state = {};

  function element(tag, value, className) {
    const el = document.createElement(tag);
    if (value !== undefined) el.textContent = value;
    if (className) el.className = className;
    return el;
  }

  function mathReady() {
    if (window.MathJax?.startup?.promise) return window.MathJax.startup.promise;
    return new Promise(resolve => {
      const script = find("mathjax");
      const fallback = setTimeout(resolve, 5500);
      script.addEventListener("load", () => {
        clearTimeout(fallback);
        Promise.resolve(window.MathJax?.startup?.promise).then(resolve, resolve);
      }, {once:true});
      script.addEventListener("error", () => { clearTimeout(fallback); resolve(); }, {once:true});
    });
  }

  const ready = mathReady();
  function renderMath(root) {
    mathQueue = mathQueue.then(async () => {
      await ready;
      if (root.isConnected && typeof window.MathJax?.typesetPromise === "function") {
        await window.MathJax.typesetPromise([root]);
      }
    }).catch(() => { /* Keep the original text readable if the CDN is unavailable. */ });
    return mathQueue;
  }

  function solution(text, label) {
    const details = element("details", undefined, "mk-solution");
    const body = element("div", text, "mk-math");
    details.append(element("summary", label), body);
    details.addEventListener("toggle", () => {
      if (details.open) renderMath(body);
    });
    return details;
  }

  async function request(url, options) {
    const response = await fetch(url, {headers: {Accept: "application/json"}, ...options});
    if (!response.ok) {
      const error = new Error("Request failed");
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  function renderLessons(sections) {
    const nav = find("topic-nav");
    const list = find("lesson-list");
    nav.replaceChildren();
    list.replaceChildren();
    for (const [i, section] of sections.entries()) {
      const id = "lesson-" + (i + 1);
      const title = section.title.replace(/^\d+\.\s*/, "");
      const jump = element("a", title);
      jump.href = "#" + id;
      nav.append(jump);
      const card = element("article", undefined, "mk-card");
      card.id = id;
      const header = element("h3");
      header.append(element("span", String(i + 1).padStart(2,"0"), "mk-section-number"),
        document.createTextNode(title));
      const example = element("section", undefined, "mk-example");
      const lesson = element("div", section.body, "mk-math");
      const prompt = element("div", section.example.prompt, "mk-math");
      example.append(element("h4", "例題"), prompt, solution(section.example.solution, "例題の解答を見る"));
      card.append(header);
      // Course content selects an illustration by key, never by an arbitrary URL.
      const diagram = section.figure;
      if (name === "complex" && diagram &&
          ["paths", "annulus", "residue", "fourier", "laplace"].includes(diagram.key)) {
        const figure = element("figure", undefined, "mk-course-figure");
        const img = element("img");
        img.src = "/static/complex-figures/" + diagram.key + ".svg";
        img.alt = diagram.alt;
        img.loading = "lazy";
        img.width = 440;
        img.height = 226;
        figure.append(img, element("figcaption", diagram.caption));
        card.append(figure);
      }
      card.append(lesson, example);
      list.append(card);
      renderMath(lesson);
      renderMath(prompt);
    }
  }

  function renderReferences(references) {
    const list = find("reference-list");
    list.replaceChildren();
    for (const reference of references) {
      const item = element("li", reference.citation);
      if (reference.url) {
        const url = new URL(reference.url);
        if (url.protocol === "https:" || url.protocol === "http:") {
          const a = element("a", reference.url);
          a.href = url.href;
          item.append(document.createTextNode(" "), a);
        }
      }
      list.append(item);
    }
  }

  function queue() {
    const group = select.selectedIndex === 0 ? "all" : "topic:" + select.value;
    const key = mode.value === "all" ? group : mode.value + ":" + group;
    if (!Array.isArray(state[key]?.seen)) state[key] = {seen: [], last: ""};
    return state[key];
  }

  function selectedTotal() {
    return select.value ? content.topics.find(x => x.name === select.value)?.count ?? 0 : content.total;
  }

  function setProgress() {
    const total = mode.value === "all" ? selectedTotal() : queue().total;
    if (total === undefined) {
      progress.textContent = "記録に合う問題から出題します。";
      return;
    }
    if (!total) { progress.textContent = ""; return; }
    const n = Math.min(queue().seen.length, total);
    progress.textContent = `この範囲：${n} / ${total} 問を出題済み` +
      (n === total ? "。次は新しい周回になります。" : "");
  }

  function resetDisplay() {
    if (typeof window.MathJax?.typesetClear === "function") window.MathJax.typesetClear([result]);
    result.replaceChildren();
    result.hidden = true;
    practiceStatus.textContent = "";
    practiceStatus.classList.remove("mk-error");
    draw.textContent = "問題を生成";
  }

  function displayRecord() {
    login.hidden = account;
    find("practice-mode-wrap").hidden = !account;
    if (account) {
      recordSummary.textContent = recordData
        ? `アカウントの記録：解けた ${recordData.solved} 問・要復習 ${recordData.review} 問`
        : "演習結果はアカウントに保存されます。";
    }
  }

  function signInAgain() {
    account = false;
    recordData = null;
    mode.value = "all";
    login.textContent = "再ログインして演習結果を保存";
    displayRecord();
  }

  function rating(p) {
    const group = element("div", undefined, "mk-rating");
    const note = element("p", undefined, "mk-rating-status");
    note.setAttribute("role", "status");
    const buttons = [];
    const labels = {solved:"解けた", review:"要復習", clear:"記録を取り消す"};
    function update() {
      const current = recordData?.records?.[p.id];
      for (const [button, key] of buttons) {
        if (key === "clear") button.hidden = !current;
        else button.setAttribute("aria-pressed", String(current === key));
      }
    }
    for (const key of Object.keys(labels)) {
      const button = element("button", labels[key], "mk-button");
      button.type = "button";
      buttons.push([button, key]);
      button.addEventListener("click", async () => {
        for (const [pageButton] of buttons) pageButton.disabled = true;
        draw.disabled = true;
        select.disabled = mode.disabled = true;
        try {
          const body = new URLSearchParams({state:key});
          recordData = await request(recordEndpoint + "/" + encodeURIComponent(p.id), {method:"POST", body});
          for (const [queueKey, q] of Object.entries(state)) {
            if (queueKey.startsWith("review:") || queueKey.startsWith("unseen:")) delete q.total;
          }
          update();
          displayRecord();
          setProgress();
          note.textContent = key === "clear" ? "記録を取り消しました。" : "記録しました。";
          if (key === "clear") buttons[0][0].focus();
        } catch (error) {
          if (error.status === 401) {
            signInAgain();
            group.hidden = true;
            note.textContent = "ログインし直すと記録できます。";
          } else {
            note.textContent = "保存できませんでした。もう一度お試しください。";
          }
        } finally {
          for (const [pageButton] of buttons) pageButton.disabled = false;
          draw.disabled = select.disabled = mode.disabled = false;
        }
      });
      group.append(button);
    }
    update();
    return [group, note];
  }

  function renderProblem(p) {
    resetDisplay();
    const panel = element("article", undefined, "mk-problem");
    const heading = element("h3", (p.category || p.topic) + "：演習問題");
    if (p.category && p.category !== p.topic) panel.append(element("p", p.topic, "mk-muted"));
    const prompt = element("div", p.prompt, "mk-math");
    panel.prepend(heading);
    panel.append(prompt, solution(p.solution, "演習問題の解答を見る"));
    if (account) panel.append(...rating(p));
    result.append(panel);
    result.hidden = false;
    renderMath(prompt);
    draw.textContent = "次の問題を生成";
  }

  async function newProblem() {
    const q = queue();
    draw.disabled = select.disabled = mode.disabled = true;
    practiceStatus.textContent = "問題を選んでいます…";
    practiceStatus.classList.remove("mk-error");
    try {
      const params = new URLSearchParams({topic: select.value, seen: q.seen.join(","), previous: q.last, mode: mode.value});
      const response = await request(endpoint + "/practice?" + params);
      q.total = response.total;
      if (!response.problem) {
        resetDisplay();
        setProgress();
        practiceStatus.textContent = mode.value === "review" ? "この範囲に要復習の問題はありません。"
          : "この範囲の問題はすべて記録済みです。";
        return;
      }
      if (response.restarted) q.seen = [];
      q.seen.push(response.problem.id);
      q.last = response.problem.id;
      try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch (_) {}
      renderProblem(response.problem);
      setProgress();
      practiceStatus.textContent = response.restarted ? "新しい周回を始めました。" : "問題を出題しました。";
    } catch (error) {
      if (error.status === 401) signInAgain();
      practiceStatus.textContent = error.status === 401 ? "ログインし直すとこのモードを使えます。"
        : "問題を読み込めませんでした。もう一度お試しください。";
      practiceStatus.classList.add("mk-error");
    } finally {
      draw.disabled = select.disabled = mode.disabled = false;
    }
  }

  async function load() {
    status.textContent = "教材を読み込んでいます…";
    status.classList.remove("mk-error");
    retry.hidden = true;
    try {
      content = await request(endpoint);
      find("module-subtitle").textContent = content.subtitle;
      find("module-content").hidden = false;
      renderLessons(content.sections);
      renderReferences(content.references);
      find("bank-summary").textContent =
        `全${content.total}問。選んだ範囲で一巡するまで同じ問題は出ません。`;
      select.replaceChildren(element("option", "すべての分野"));
      select.firstChild.value = "";
      for (const topic of content.topics) {
        const o = element("option", `${topic.name}（${topic.count}問）`);
        o.value = topic.name;
        select.append(o);
      }
      displayRecord();
      if (account) {
        const preferred = new URLSearchParams(location.search).get("mode");
        if (preferred === "unseen" || preferred === "review") mode.value = preferred;
        draw.disabled = mode.disabled = select.disabled = true;
        try { recordData = await request(recordEndpoint); displayRecord(); }
        catch (error) { if (error.status === 401) signInAgain(); }
        finally { draw.disabled = mode.disabled = select.disabled = false; }
      }
      setProgress();
      status.textContent = "";
    } catch (_) {
      find("module-content").hidden = true;
      status.textContent = "教材を読み込めませんでした。";
      status.classList.add("mk-error");
      retry.hidden = false;
    }
  }

  draw.addEventListener("click", newProblem);
  for (const filter of [select, mode]) filter.addEventListener("change", () => { resetDisplay(); setProgress(); });
  retry.addEventListener("click", load);
  load();
})();
