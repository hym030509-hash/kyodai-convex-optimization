(() => {
  "use strict";
  const name = document.body.dataset.module;
  if (!["ode", "complex", "optimization"].includes(name)) return;
  const endpoint = "/api/learning/" + name;
  const find = id => document.getElementById(id);
  const status = find("module-status");
  const retry = find("retry-module");
  const select = find("practice-topic");
  const kind = find("practice-kind");
  const form = find("practice-form");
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
  const storageKey = "learning-practice:" + name + ":types1";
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

  function mathBlocks(text, headingLevel = "h4") {
    const block = element("div", undefined, "mk-structured-math");
    let buffer = [];
    const flush = () => {
      const lines = buffer.join("\n").trim();
      if (lines) block.append(element("div", lines, "mk-math"));
      buffer = [];
    };
    for (const line of text.split("\n")) {
      const heading = /^【([^】]+)】\s*$/.exec(line);
      if (heading) {
        flush();
        block.append(element(headingLevel, heading[1], "mk-reading-heading"));
      } else buffer.push(line);
    }
    flush();
    return block;
  }

  function workedSolution(item, label, headingLevel = "h5") {
    if (!item.alternate) return solution(item.solution, label);
    const details = element("details", undefined, "mk-solution");
    const body = element("div", undefined, "mk-multiple-solutions");
    for (const [number, title, text] of [
      ["1", item.method || "基本の解法", item.solution],
      ["2", item.alternate.title, item.alternate.body],
    ]) {
      const part = element("section", undefined, "mk-method");
      part.append(element(headingLevel, "解法 " + number + "｜" + title), mathBlocks(text, headingLevel === "h5" ? "h6" : "h5"));
      body.append(part);
    }
    if (item.compare) body.append(element("p", item.compare, "mk-math mk-method-compare"));
    details.append(element("summary", label + "（2通り）"), body);
    details.addEventListener("toggle", () => {
      if (details.open) renderMath(body);
    });
    return details;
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

  function questionPrompt(problem) {
    const shell = element("div", undefined, "mk-math");
    if (problem.format !== "multi") {
      shell.textContent = problem.prompt;
      return shell;
    }
    const parts = problem.prompt.split(/^[ \t]*[（(](\d+)[）)][ \t]*/m);
    if (parts.length < 5) {
      shell.textContent = problem.prompt;
      return shell;
    }
    if (parts[0].trim()) shell.append(element("p", parts[0].trim()));
    const list = element("ol", undefined, "mk-question-parts");
    for (let i = 1; i < parts.length; i += 2) {
      const part = element("li", parts[i + 1].trim());
      part.value = Number(parts[i]);
      list.append(part);
    }
    shell.append(list);
    return shell;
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

  function integralExplorer() {
    const panel = element("section", undefined, "mk-integral-demo");
    panel.append(element("h4", "円を動かしてから、留数を足す"));
    panel.append(element("p", "被積分関数：$\\frac{1}{(z-1)(z-3)}$。半径と進む向きを変えて、どの極が入るか確かめよう。"));
    const controls = element("div", undefined, "mk-demo-controls");
    function select(label, entries, initial) {
      const wrap = element("label", label);
      const control = element("select");
      for (const [value, caption] of entries) {
        const option = element("option", caption);
        option.value = value;
        control.append(option);
      }
      control.value = initial;
      wrap.append(control);
      controls.append(wrap);
      return control;
    }
    const radius = select("半径", [["0.5", "0.5"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]], "2");
    const direction = select("向き", [["ccw", "反時計回り"], ["cw", "時計回り"]], "ccw");
    const ns = "http://www.w3.org/2000/svg";
    function node(tag, attrs, label) {
      const it = document.createElementNS(ns, tag);
      Object.entries(attrs).forEach(([key, value]) => it.setAttribute(key, value));
      if (label) it.textContent = label;
      return it;
    }
    const svg = node("svg", {viewBox:"0 0 440 250", role:"img", "aria-labelledby":"integral-demo-title"});
    const title = node("title", {id:"integral-demo-title"});
    const contour = node("circle", {cx:182, cy:121, fill:"#d9f1f5", stroke:"#17637a", "stroke-width":2});
    const arrow = node("path", {fill:"#17637a"});
    const p1 = node("circle", {cx:207, cy:121, r:5, stroke:"#963c22", "stroke-width":1.5});
    const p3 = node("circle", {cx:257, cy:121, r:5, stroke:"#963c22", "stroke-width":1.5});
    svg.append(title, contour, node("path", {d:"M38 121H403 M182 231V11", fill:"none", stroke:"#718096"}),
      arrow, p1, p3, node("text",{x:165,y:142},"0"), node("text",{x:203,y:145},"1"),
      node("text",{x:254,y:145},"3"), node("text",{x:338,y:111},"Re z"));
    const result = element("p", undefined, "mk-demo-result mk-math");
    result.setAttribute("aria-live", "polite");
    function update() {
      const r = Number(radius.value);
      const clockwise = direction.value === "cw";
      const y = 121 - 25 * r;
      contour.setAttribute("r", String(r * 25));
      arrow.setAttribute("d", clockwise
        ? "M191 " + y + " l-13 -6 v12 z"
        : "M173 " + y + " l13 -6 v12 z");
      for (const [x, pole] of [[1, p1], [3, p3]]) {
        pole.setAttribute("fill", r > x ? "#963c22" : (r === x ? "#ffb65c" : "#fff"));
      }
      const explanation = r === 1 || r === 3
        ? "極 $z=" + r + "$ が経路上。通常の積分としては扱えず、留数定理はそのまま使えない。"
        : r < 1 ? "内側に極なし。積分は $0$。"
        : r < 3 ? "内側の極は $z=1$ のみ。留数は $-\\tfrac12$。積分は " + (clockwise ? "$\\pi i$。" : "$-\\pi i$。")
        : "極 $z=1$ と $z=3$ が内側。留数 $-\\tfrac12$ と $\\tfrac12$ が打ち消し合い、積分は $0$。";
      title.textContent = "半径 " + r + (clockwise ? "、時計回り。" : "、反時計回り。");
      if (result.isConnected && typeof window.MathJax?.typesetClear === "function") window.MathJax.typesetClear([result]);
      result.textContent = explanation;
      if (result.isConnected) renderMath(result);

    }
    radius.addEventListener("change", update);
    direction.addEventListener("change", update);
    panel.append(controls, svg, result);
    update();
    return panel;
  }

  function theoremGuide(rows) {
    const guide = element("section", undefined, "mk-theorem-guide");
    guide.append(element("h4", "図を描いたあと、どの定理を使うか"));
    const list = element("dl");
    for (const [condition, action] of rows) {
      list.append(element("dt", condition), element("dd", action));
    }
    guide.append(list);
    return guide;
  }

  const chapterTitle = section => section.title.replace(/^\d+\.\s*/, "");
  const chapterId = (section, index) => section.anchor || "lesson-" + (index + 1);
  const chapterBadge = (sections, index) =>
    sections[index].anchor === "intro" ? "導入" :
      String(index + (sections[0].anchor === "intro" ? 0 : 1)).padStart(2, "0");
  let renderedChapter = -1;

  function chapterFromHash(sections) {
    const index = sections.findIndex((section, i) => "#" + chapterId(section, i) === location.hash);
    if (index >= 0 && index < sections.length) return index;
    if (name === "optimization") {
      const old = {"#prerequisites": "入門", "#theory": "入門", "#algorithms": "ユークリッド空間", "#advanced": "リーマン多様体"};
      const group = old[location.hash];
      if (group) return sections.findIndex(section => section.group === group);
    }
    return -1;
  }

  function scrollToChapter(index, moveFocus) {
    requestAnimationFrame(() => {
      const article = find(chapterId(content.sections[index], index));
      if (!article) return;
      if (moveFocus) article.querySelector("h3")?.focus({preventScroll:true});
      const target = window.matchMedia("(max-width: 820px)").matches
        ? article.closest(".mk-chapter-layout") : article;
      target?.scrollIntoView({block:"start"});
    });
  }

  function renderLessons(sections) {
    const sidebar = find("topic-nav");
    const picker = find("chapter-select");
    sidebar.replaceChildren();
    picker.replaceChildren();
    let activeGroup;
    let linkList = sidebar, optionList = picker;
    for (const [i, section] of sections.entries()) {
      if (section.group !== activeGroup) {
        activeGroup = section.group;
        linkList = sidebar;
        optionList = picker;
        if (activeGroup) {
          const label = element("p", activeGroup, "mk-chapter-group-title");
          label.id = "chapter-group-" + i;
          linkList = element("div", undefined, "mk-chapter-group");
          linkList.setAttribute("role", "group");
          linkList.setAttribute("aria-labelledby", label.id);
          sidebar.append(label, linkList);
          optionList = element("optgroup");
          optionList.label = activeGroup;
          picker.append(optionList);
        }
      }
      const title = chapterBadge(sections, i) + "　" + chapterTitle(section);
      const hash = "#" + chapterId(section, i);
      const link = element("a", title);
      link.href = hash;
      linkList.append(link);
      const option = element("option", title);
      option.value = hash;
      optionList.append(option);
    }
    const requested = chapterFromHash(sections);
    displayChapter(sections, Math.max(0, requested));
    if (requested >= 0) scrollToChapter(requested, false);
  }

  function displayChapter(sections, index) {
    const section = sections[index];
    if (!section) return;
    const list = find("lesson-list");
    const id = chapterId(section, index);
    const hash = "#" + id;
    find("chapter-select").value = hash;
    const badge = chapterBadge(sections, index);
    const total = sections.length - (sections[0].anchor === "intro" ? 1 : 0);
    find("chapter-position").textContent = badge === "導入" ? "導入 / 本編 " + total + " 章" :
      Number(badge) + " / " + total + " 章";
    for (const link of find("topic-nav").querySelectorAll("a")) {
      if (link.getAttribute("href") === hash) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    if (renderedChapter === index && find(id)) return;
    renderedChapter = index;
    if (typeof window.MathJax?.typesetClear === "function") window.MathJax.typesetClear([list]);
    list.replaceChildren();
    const card = element("article", undefined, "mk-card");
    card.id = id;
    const title = chapterTitle(section);
    const header = element("h3");
    header.tabIndex = -1;
    header.append(element("span", badge, "mk-section-number"),
      document.createTextNode(title));
    const example = element("section", undefined, "mk-example");
    const lesson = section.structured ? mathBlocks(section.body) : element("div", section.body, "mk-math");
    const prompt = element("div", section.example.prompt, "mk-math");
    example.append(element("h4", "例題"), prompt, workedSolution(section.example, "例題の解答を見る"));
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
      figure.append(img, element("figcaption", diagram.caption, "mk-math"));
      card.append(figure);
    }
    card.append(lesson);
    if (name === "complex" && Array.isArray(section.decision)) {
      card.append(theoremGuide(section.decision));
    }
    if (name === "complex" && section.figure?.key === "residue") {
      card.append(integralExplorer());
    }
    if (name === "complex" && section.checkpoint) {
      card.append(solution(section.checkpoint.solution, section.checkpoint.prompt));
    }
    card.append(example);
    if (name === "ode" && content.topics.some(topic => topic.name === section.title)) {
      const practice = element("a", "この章の問題を練習する →", "mk-chapter-practice");
      practice.href = "#practice";
      practice.addEventListener("click", event => {
        if (select.disabled) { event.preventDefault(); return; }
        select.value = section.title;
        resetDisplay();
        setProgress();
      });
      card.append(practice);
    }
    const pager = element("nav", undefined, "mk-chapter-pager");
    pager.setAttribute("aria-label", "前後の章");
    for (const [neighbor, label] of [[index - 1, "← 前の章"], [index + 1, "次の章 →"]]) {
      if (!sections[neighbor]) continue;
      const link = element("a", label);
      link.href = "#" + chapterId(sections[neighbor], neighbor);
      link.setAttribute("aria-label", label + "：" + chapterTitle(sections[neighbor]));
      pager.append(link);
    }
    list.append(card, pager);
    renderMath(card);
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
    const key = [mode.value, kind.value, form.value, group].join(":");
    if (!Array.isArray(state[key]?.seen)) state[key] = {seen: [], last: ""};
    return state[key];
  }

  function selectedTotal() {
    return content.facets.filter(row =>
      (!select.value || row.topic === select.value) &&
      (kind.value === "all" || row.kind === kind.value) &&
      (form.value === "all" || row.format === form.value)
    ).reduce((total, row) => total + row.count, 0);
  }

  function setBusy(busy) {
    draw.disabled = busy;
    for (const filter of [select, mode, kind, form]) filter.disabled = busy;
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
        setBusy(true);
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
          setBusy(false);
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
    const badges = element("p", undefined, "mk-question-badges");
    badges.append(element("span", {calculation:"計算", derivation:"導出", proof:"証明"}[p.kind]),
      element("span", p.format === "multi" ? "小問つきの大問" : "単問"));
    if (p.category && p.category !== p.topic) panel.append(element("p", p.topic, "mk-muted"));
    const prompt = questionPrompt(p);
    panel.prepend(heading);
    heading.after(badges);
    panel.append(prompt, workedSolution(p, "演習問題の解答を見る", "h4"));
    if (account) panel.append(...rating(p));
    result.append(panel);
    result.hidden = false;
    renderMath(prompt);
    draw.textContent = "次の問題を生成";
  }

  async function newProblem() {
    const q = queue();
    setBusy(true);
    practiceStatus.textContent = "問題を選んでいます…";
    practiceStatus.classList.remove("mk-error");
    try {
      const params = new URLSearchParams({topic: select.value, seen: q.seen.join(","), previous: q.last,
        mode: mode.value, kind: kind.value, form: form.value});
      const response = await request(endpoint + "/practice?" + params);
      q.total = response.total;
      if (!response.problem) {
        resetDisplay();
        setProgress();
        practiceStatus.textContent = !selectedTotal() ? "この組み合わせの問題はまだありません。条件を変えてください。"
          : mode.value === "review" ? "この条件に要復習の問題はありません。"
          : "この条件の問題はすべて記録済みです。";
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
      setBusy(false);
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
      const count = item => content.facets.filter(row => row.kind === item).reduce((n, row) => n + row.count, 0);
      find("bank-summary").textContent =
        "全" + content.total + "問（計算 " + count("calculation") + "・導出 " + count("derivation") +
        "・証明 " + count("proof") + "）。選んだ条件で一巡するまで同じ問題は出ません。";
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
        setBusy(true);
        try { recordData = await request(recordEndpoint); displayRecord(); }
        catch (error) { if (error.status === 401) signInAgain(); }
        finally { setBusy(false); }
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

  find("chapter-select").addEventListener("change", event => {
    location.hash = event.target.value;
  });
  window.addEventListener("hashchange", () => {
    if (!content) return;
    const index = chapterFromHash(content.sections);
    if (index < 0) {
      if (!location.hash) displayChapter(content.sections, 0);
      return;
    }
    displayChapter(content.sections, index);
    scrollToChapter(index, true);
  });
  draw.addEventListener("click", newProblem);
  for (const filter of [select, mode, kind, form]) filter.addEventListener("change", () => { resetDisplay(); setProgress(); });
  retry.addEventListener("click", load);
  load();
})();
