/* 独处时光日志面板 */
(function () {
  "use strict";

  var PREFIX = "/page";
  var api = null;
  var KIND_ICON = { watch: "🎬", read: "📖", study: "📚", think: "💭", tinker: "🔧" };
  var KIND_LABEL = { watch: "看电影", read: "读书", study: "学习", think: "发呆", tinker: "瞎摆弄" };
  var state = {
    kind: "",
    q: "",
    offset: 0,
    limit: 20,
    items: [],
    total: 0,
    hasMore: false,
    loading: false,
    stats: null,
  };

  function $(id) { return document.getElementById(id); }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function truncate(s, n) {
    s = String(s == null ? "" : s);
    return s.length > n ? s.slice(0, n) + "…" : s;
  }

  function pad2(n) { return n < 10 ? "0" + n : String(n); }

  function localDateStr(d) {
    return d.getFullYear() + "-" + pad2(d.getMonth() + 1) + "-" + pad2(d.getDate());
  }

  function fmtClock(ts) {
    try {
      var d = new Date(Number(ts) * 1000);
      return pad2(d.getHours()) + ":" + pad2(d.getMinutes());
    } catch (e) { return "—"; }
  }

  function fmtDur(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (sec < 60) return sec + " 秒";
    var m = Math.floor(sec / 60);
    if (m < 60) return m + " 分钟";
    var h = Math.floor(m / 60), mm = m % 60;
    return h + " 小时" + (mm ? " " + mm + " 分钟" : "");
  }

  function timeOnly(r) {
    var s = String(r.full_text || "");
    return s.length >= 16 ? s.slice(11, 16) : (r.at_text || "");
  }

  async function call(path, params) {
    if (api && api.apiGet) return await api.apiGet(PREFIX + path, params || {});
    var qs = "";
    if (params) {
      var parts = [];
      for (var k in params) {
        if (params[k] === undefined || params[k] === null || params[k] === "") continue;
        parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(params[k]));
      }
      if (parts.length) qs = "?" + parts.join("&");
    }
    var r = await fetch(PREFIX + path + qs);
    var d = await r.json();
    if (d && d.status === "ok") return d.data;
    throw new Error((d && d.message) || "请求失败");
  }

  // ---------- 概览 ----------

  function renderStats(d) {
    var s = d.stats || {};
    var cards = [
      ["今天独处", d.today.count || 0, "/ " + (d.today.max || 0) + " 次", "today"],
      ["累计独处", s.total || 0, "篇日志", ""],
      ["看完电影", (s.films_finished || 0) + " / " + (s.films_total || 0), "部", ""],
      ["读完书", (s.books_finished || 0) + " / " + (s.books_total || 0), "本", ""],
      ["学过东西", ((s.by_kind && s.by_kind.study) || 0), "次", ""],
      ["悟到的道理", s.lessons_total || 0, "条", ""],
    ];
    $("stats").innerHTML = cards.map(function (c) {
      return '<div class="stat ' + c[3] + '"><div class="k">' + c[0] + '</div>' +
        '<div class="v">' + esc(c[1]) + '<small>' + esc(c[2]) + '</small></div></div>';
    }).join("");
  }

  function renderTabs(s) {
    var by = (s && s.by_kind) || {};
    $("cntAll").textContent = s ? String(s.total || 0) : "";
    $("cntWatch").textContent = String(by.watch || 0);
    $("cntRead").textContent = String(by.read || 0);
    $("cntStudy").textContent = String(by.study || 0);
    $("cntThink").textContent = String(by.think || 0);
  }

  function setBar(id, valId, cur, need, doneText) {
    var needN = Number(need) || 1;
    var curN = Math.max(0, Number(cur) || 0);
    var pct = Math.max(0, Math.min(100, curN / needN * 100));
    var bar = $(id);
    if (bar) {
      bar.style.width = pct.toFixed(1) + "%";
      bar.className = curN >= needN ? "done" : "";
    }
    var v = $(valId);
    if (v) {
      v.textContent = (curN >= needN ? "已满足 · " : "") + fmtDur(curN) + " / " + fmtDur(needN);
    }
  }

  function renderOverview(d) {
    var st = d.state || {};
    var lim = d.limits || {};
    var hero = $("hero");
    hero.className = "hero";
    var pill = "读取中…", title = "", desc = "", cls = "wait";
    if (st.busy) {
      cls = "busy";
      pill = "独处中";
      title = "她正在自己待一会儿…";
      desc = "等这一件做完，主人回来就会停。";
    } else if (st.can_run) {
      cls = "ok";
      pill = "现在空着";
      title = "现在空着，她可以自己待一会儿";
      desc = "条件都满足，下一次检查时就会自己开始。";
    } else if (!st.enabled) {
      cls = "off";
      pill = "已关闭";
      title = "独处功能关着";
      desc = (st.blockers || []).join("；") || "在配置里打开 enabled 才会启动。";
    } else {
      pill = "还没到点";
      title = "现在还不到独处的时候";
      desc = (st.blockers || []).join("；") || "再等等。";
    }
    hero.classList.add(cls);
    $("statusPill").textContent = pill;
    $("statusTitle").textContent = title;
    $("statusDesc").textContent = desc;

    setBar("idleBar", "idleVal", st.idle_seconds, st.idle_need_seconds);
    setBar("chatBar", "chatVal", st.chat_age_seconds, st.chat_need_seconds);

    // 上次独处
    var ld = d.last_diary;
    if (ld) {
      var kt = (KIND_ICON[ld.kind] || "") + " " + (KIND_LABEL[ld.kind] || ld.kind_cn || ld.kind);
      $("heroNote").innerHTML =
        '<div class="note-label">上次独处</div>' +
          '<div class="note-title">' + esc(kt) + ' · ' + esc(ld.kind === "watch" || ld.kind === "read" ? "《" + ld.title + "》" : (ld.kind === "study" ? "「" + ld.title + "」" : ld.title)) + '</div>' +
        '<div class="note-text">' + esc(truncate(ld.text, 88)) + '</div>' +
        '<div class="note-time">' + esc(ld.full_text) + '</div>';
    } else {
      $("heroNote").innerHTML = '<div class="note-label">上次独处</div><div class="note-empty">还没自己找事做过</div>';
    }
    $("heroStamp").innerHTML = '状态检查于 ' + esc(fmtClock(st.checked_at)) +
      (st.last_session_text && st.last_session_text !== "-" ? ' · 上次独处 ' + esc(st.last_session_text) : "");

    // 独处条件
    var rows = [
      ["空闲门槛", lim.idle_start_minutes + " 分钟"],
      ["聊天静默", lim.chat_quiet_minutes + " 分钟"],
      ["最小间隔", lim.min_gap_minutes + " 分钟"],
      ["每天最多", lim.max_sessions_per_day + " 次"],
      ["检查间隔", lim.check_interval_minutes + " 分钟"],
      ["播放器", d.player && d.player.enabled ? (d.player.active ? "播放中" : "开着") : "关闭"],
    ];
    if (d.model) rows.push(["本机模型", d.model]);
    $("configBox").innerHTML = '<div class="config-grid">' + rows.map(function (r) {
      return '<div class="config-row"><span>' + esc(r[0]) + '</span><b>' + esc(r[1]) + '</b></div>';
    }).join("") + '</div>';

    $("updatedAt").textContent = "更新于 " + fmtClock(d.now);
  }

  // ---------- 独处日志 ----------

  function dayLabel(day) {
    var now = new Date();
    var today = localDateStr(now);
    var y = new Date(now.getTime() - 86400000);
    if (day === today) return "今天 · " + day;
    if (day === localDateStr(y)) return "昨天 · " + day;
    return day;
  }

  function diaryCard(r) {
    var icon = KIND_ICON[r.kind] || "•";
    var kindLabel = KIND_LABEL[r.kind] || r.kind_cn || r.kind;
    var title = (r.kind === "watch" || r.kind === "read") ? "《" + (r.title || "") + "》" : (r.kind === "study" ? "「" + (r.title || "") + "」" : (r.title || ""));
    var html = '<article class="diary-card k-' + esc(r.kind) + (r.interrupted ? " interrupted" : "") + '">' +
      '<div class="dc-head">' +
        '<span class="kind-pill">' + icon + " " + esc(kindLabel) + '</span>' +
        '<span class="dc-time">' + esc(timeOnly(r)) + '</span>' +
        (r.interrupted ? '<span class="tag warn">中途被叫走</span>' : '') +
      '</div>' +
      '<h3 class="dc-title">' + esc(title) + '</h3>' +
      '<p class="dc-text">' + esc(r.text) + '</p>';
    if (r.lesson) {
      html += '<div class="dc-lesson"><span class="dc-lesson-label">🌱 收获</span>' + esc(r.lesson) + '</div>';
    }
    html += '</article>';
    return html;
  }

  function renderDiary() {
    var list = $("diaryList");
    if (!state.items.length) {
      var msg;
      if (state.q) msg = '没搜到「' + state.q + '」相关的独处记录。';
      else if (state.kind) msg = "她还没有" + (KIND_LABEL[state.kind] || "") + "的记录。";
      else msg = "她还没自己找事做过。等电脑空下来，她就会去看点、读点、发会儿呆。";
      list.innerHTML = '<div class="empty">' + esc(msg) + '</div>';
    } else {
      var html = "", lastDay = "";
      state.items.forEach(function (r) {
        var day = String(r.full_text || "").slice(0, 10);
        if (day && day !== lastDay) {
          html += '<div class="day-label"><span>' + esc(dayLabel(day)) + '</span></div>';
          lastDay = day;
        }
        html += diaryCard(r);
      });
      list.innerHTML = html;
    }
    $("diaryFoot").textContent = state.total
      ? "显示 " + state.items.length + " / " + state.total + " 条"
      : "";
    $("moreBtn").hidden = !state.hasMore;
    $("diaryHint").textContent = (state.kind || state.q)
      ? "筛选：" + [state.kind ? (KIND_LABEL[state.kind] || state.kind) : "", state.q ? "「" + state.q + "」" : ""].filter(Boolean).join(" · ")
      : "她每次看完、读完、发完呆后留下的记录";
  }

  async function loadDiary(reset) {
    if (reset) {
      state.offset = 0;
      state.items = [];
      state.hasMore = false;
      $("diaryList").innerHTML = '<div class="empty">加载中…</div>';
    }
    if (state.loading) return;
    state.loading = true;
    var btns = document.querySelectorAll("#kindTabs .tab");
    for (var i = 0; i < btns.length; i++) {
      btns[i].classList.toggle("on", btns[i].getAttribute("data-kind") === state.kind);
    }
    try {
      var params = { limit: state.limit, offset: state.offset };
      if (state.kind) params.kind = state.kind;
      if (state.q) params.q = state.q;
      var d = await call("/diary", params);
      if (reset) state.items = d.items || [];
      else state.items = state.items.concat(d.items || []);
      state.total = d.total || 0;
      state.hasMore = !!d.has_more;
      state.offset = state.items.length;
      renderDiary();
    } catch (e) {
      if (reset) $("diaryList").innerHTML = '<div class="empty">加载失败：' + esc(e.message) + '</div>';
      $("diaryFoot").textContent = "加载失败：" + e.message;
    } finally {
      state.loading = false;
    }
  }

  // ---------- 侧栏：电影 / 书 / 收获 ----------

  function mediaItem(x, isFilm) {
    var icon = isFilm ? "🎬" : "📖";
    var pct = Math.max(0, Math.min(100, Number(x.percent) || 0));
    var stText = x.finished ? "已看完" : (isFilm ? pct.toFixed(0) + "%" : "已读 " + pct.toFixed(0) + "%");
    var sub = "";
    if (x.updated_text && x.updated_text !== "-") sub += "上次 " + esc(x.updated_text);
    if (isFilm && x.duration) {
      sub += (sub ? " · " : "") + "看到 " + Math.round(Number(x.position) || 0) + " 秒 / 共 " + Math.round(Number(x.duration) || 0) + " 秒";
    }
    if (!isFilm && x.size) {
      sub += (sub ? " · " : "") + Math.round(Number(x.cursor) || 0) + " / " + Math.round(Number(x.size) || 0) + " 字";
    }
    var quote = x.last_diary ? '<div class="media-quote">“' + esc(truncate(x.last_diary, 62)) + '”</div>' : "";
    return '<div class="media-item">' +
      '<div class="media-head"><span class="media-title">' + icon + ' ' + esc(x.title || "未命名") + '</span>' +
      '<span class="media-st' + (x.finished ? ' done' : '') + '">' + stText + '</span></div>' +
      '<div class="track small"><i style="width:' + pct.toFixed(1) + '%" class="' + (x.finished ? 'done' : '') + '"></i></div>' +
      (sub ? '<div class="media-meta">' + sub + '</div>' : '') + quote + '</div>';
  }

  function renderMedia(d) {
    var films = d.films || [];
    var books = d.books || [];
    var h = "";
    if (films.length) {
      h += '<div class="media-group-title">电影 <em>' + films.length + '</em></div>';
      h += films.map(function (x) { return mediaItem(x, true); }).join("");
    }
    if (books.length) {
      h += '<div class="media-group-title">书 <em>' + books.length + '</em></div>';
      h += books.map(function (x) { return mediaItem(x, false); }).join("");
    }
    $("mediaBox").innerHTML = h || '<div class="empty small-empty">还没有正在看的电影或书。<br>放一点进 movies / books 文件夹，她闲下来就会去翻。</div>';
    $("mediaHint").textContent = (films.length || books.length) ? (films.length + " 部 · " + books.length + " 本") : "";

    var lessons = d.lessons || [];
    $("lessonHint").textContent = lessons.length ? lessons.length + " 条" : "";
    $("lessonsBox").innerHTML = lessons.length
      ? lessons.slice(0, 14).map(function (x) {
          return '<div class="lesson-item">' +
            '<div class="lesson-meta">' + esc(x.at_text) + ' · ' + esc(x.kind_cn || "") +
            ((x.kind === "watch" || x.kind === "read") ? '《' + esc(x.title || "") + '》' : "") + '</div>' +
            '<div class="lesson-text">' + esc(x.text) + '</div></div>';
        }).join("")
      : '<div class="empty small-empty">还没有从独处里悟出什么。<br>看完、读完以后会记在这里。</div>';
  }

  // ---------- 刷新 ----------

  async function refreshAll() {
    $("refreshBtn").disabled = true;
    $("updatedAt").textContent = "刷新中…";
    try {
      var arr = await Promise.all([call("/overview"), call("/media")]);
      var d = arr[0], md = arr[1];
      state.stats = d.stats || {};
      renderOverview(d);
      renderStats(d);
      renderTabs(d.stats || {});
      renderMedia(md || {});
      await loadDiary(true);
  $("foot").textContent = "共 " + (d.stats && d.stats.total || 0) + " 篇独处日志 · 她看完、读完、学完、发完呆后都会记在这里";
    } catch (e) {
      $("foot").textContent = "加载失败：" + (e && e.message ? e.message : e);
      if ($("diaryList").children.length <= 1) {
        $("diaryList").innerHTML = '<div class="empty">加载失败：' + esc(e && e.message ? e.message : e) + '</div>';
      }
    } finally {
      $("refreshBtn").disabled = false;
    }
  }

  function bind() {
    $("refreshBtn").addEventListener("click", refreshAll);
    $("kindTabs").addEventListener("click", function (ev) {
      var b = ev.target.closest ? ev.target.closest("button.tab") : null;
      if (!b) return;
      state.kind = b.getAttribute("data-kind") || "";
      loadDiary(true);
    });
    var timer = null;
    $("searchInput").addEventListener("input", function () {
      var v = $("searchInput").value.trim();
      $("clearSearch").hidden = !v;
      clearTimeout(timer);
      timer = setTimeout(function () {
        state.q = v;
        loadDiary(true);
      }, 250);
    });
    $("searchInput").addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        clearTimeout(timer);
        state.q = $("searchInput").value.trim();
        loadDiary(true);
      }
    });
    $("clearSearch").addEventListener("click", function () {
      $("searchInput").value = "";
      state.q = "";
      $("clearSearch").hidden = true;
      loadDiary(true);
    });
    $("moreBtn").addEventListener("click", function () { loadDiary(false); });
  }

  (function init() {
    var tries = 0;
    var t = setInterval(function () {
      if (window.AstrBotPluginPage) {
        api = window.AstrBotPluginPage;
        clearInterval(t);
        refreshAll();
      } else if (++tries > 40) {
        clearInterval(t);
        refreshAll();
      }
    }, 100);
    bind();
  })();
})();
