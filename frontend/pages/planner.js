import {can, esc, flash} from "/ui.js";
import {dateLabel, dayLabel, feedLabels, mountLabels, orderStates, periodLabels} from "../counter.js";
import {action, heading} from "../components/status.js";
import {loadSlots, loadZones, redispatch, submitPlan} from "../workbench.js";

const today = () => new Date().toISOString().slice(0, 10);

function orderForm(zones) {
  if (!can("operator", "admin")) return "";
  return `<form id="plan-form" class="plan-form">
    <div class="compact-controls">
      <label>日期<input name="lesson_date" type="date" value="${today()}" required></label>
      <label>课时<select name="period">${Object.entries(periodLabels)
        .map(([value, text]) => `<option value="${value}">${text}</option>`).join("")}</select></label>
    </div>
    <label>训练组<input name="training_group" value="周三青训组" minlength="2" maxlength="50" required></label>
    <div class="compact-controls">
      <label>机位<select name="mount_point"><option value="center">中轨</option>
        <option value="left">左轨</option><option value="right">右轨</option></select></label>
      <label>出球方式<select name="feed"><option value="flat">平球</option>
        <option value="topspin">上旋</option></select></label>
    </div>
    <fieldset class="zone-order"><legend>练球顺序（按落点先后勾选，顺序即勾选次序）</legend>
      <ol id="zone-sequence" class="zone-sequence"></ol>
      <div class="zone-pickers">${zones.map(zone => `
        <label class="zone-pick"><input type="checkbox" value="${esc(zone.code)}" data-label="${esc(zone.label)}">
        <span>${esc(zone.label)}</span><small>${zone.x_min}–${zone.x_max} / ${zone.y_min}–${zone.y_max} cm</small></label>`).join("")}
      </div>
    </fieldset>
    <button type="submit">提交练习单并排课</button>
    <p role="status" data-status hidden></p>
  </form>`;
}

function steps(order) {
  if (!order.steps?.length) {
    return order.blocked_zones
      ? `<p class="blocked-note">${esc(order.note || "有区打不到")}</p>`
      : `<p class="empty">尚未配齐安全档。</p>`;
  }
  return `<ol class="plan-steps">${order.steps.map((step, i) => `
    <li><span class="step-no">${i + 1}</span>
      <div><strong>${esc(step.zone_label)}</strong>
      <small>${esc(step.profile_code)} · ${mountLabels[step.mount_point]} · ${feedLabels[step.feed]}
       · ${step.rpm} rpm / ${step.tilt}°</small></div></li>`).join("")}</ol>`;
}

function orderCard(order) {
  return `<article class="plan-ticket s-${esc(order.state)}">
    <header><div><h3>${esc(order.training_group)}</h3>
      <span>${esc(order.code)} · 报名序号 ${order.seq} · ${mountLabels[order.mount_point]} · ${feedLabels[order.feed]}</span></div>
      <span class="profile-state s-${esc(order.state)}">${esc(orderStates[order.state] || order.state)}</span></header>
    <p class="move-note">练球落点 ${order.zones.length} 区 · 整堂课挪机 <strong>${order.move_count}</strong> 次
      ${order.scheduled_at ? ` · 占机于 ${dateLabel(order.scheduled_at)}` : ""}</p>
    ${steps(order)}
    ${order.note && order.state !== "blocked" ? `<p class="validation-note">${esc(order.note)}</p>` : ""}
  </article>`;
}

function slotCard(slot) {
  const holder = slot.orders.find(row => row.state === "scheduled");
  return `<section class="slot-card">
    <header><h3>${esc(slot.slot_label)} · ${dayLabel(slot.lesson_date)}</h3>
      <span class="tag">${holder ? "占机：" + esc(holder.code) : "发球机空闲"}</span></header>
    ${slot.blocked_count ? `<div class="blocked-note">本课时有练习单存在打不到的落点，已按区名上报并跳过：
      <ul class="blocked-list">${slot.blocked_report.map(item =>
        `<li>${esc(item.code)}：${item.labels.map(esc).join("、")}</li>`).join("")}</ul></div>` : ""}
    <div class="slot-orders">${slot.orders.map(orderCard).join("") || '<p class="empty">该课时还没有练习单。</p>'}</div>
    ${can("operator", "admin") ? `<button class="quiet" type="button" data-redispatch="${esc(slot.code)}"
       data-date="${dayLabel(slot.lesson_date)}" data-period="${esc(slot.period)}">按报名顺序重新排课</button>` : ""}
  </section>`;
}

export async function plannerPage(root) {
  let zones = [];
  let day = today();
  async function draw() {
    const [zoneList, board] = await Promise.all([
      zones.length ? Promise.resolve(zones) : loadZones(),
      loadSlots(day),
    ]);
    zones = zoneList;
    root.innerHTML = `<div class="bounce planner-page">
      ${heading("练球排课", "一台发球机 · 同课时一张练习单占机 · 按报名顺序配齐")}
      <div class="planner-layout">
        <aside class="court-side"><h2>练习单</h2>${orderForm(zones)}</aside>
        <section class="court-side"><div class="log-toolbar"><h2>课时占机板</h2>
          <label>日期<input id="slot-date" type="date" value="${esc(day)}"></label></div>
          <div class="slot-list">${board.slots.map(slotCard).join("") ||
            '<p class="empty">当日还没有课时单，先在左侧提交一张练习单。</p>'}</div>
        </section>
      </div>
    </div>`;
    bindForm(root);
    root.querySelector("#slot-date").onchange = async event => {
      day = event.target.value;
      await draw();
    };
    root.querySelectorAll("[data-redispatch]").forEach(button => {
      button.onclick = () => action(button, button.closest(".slot-card"), async () => {
        await redispatch(button.dataset.date, button.dataset.period);
        await draw();
      });
    });
  }

  function bindForm(rootEl) {
    const form = rootEl.querySelector("#plan-form");
    if (!form) return;
    const sequence = form.querySelector("#zone-sequence");
    const picked = [];
    const labelByCode = Object.fromEntries(
      [...form.querySelectorAll(".zone-pick input")].map(box => [box.value, box.dataset.label]));
    const renderSequence = () => {
      sequence.innerHTML = picked.map((code, i) =>
        `<li><span class="step-no">${i + 1}</span>${esc(labelByCode[code])}<small>${esc(code)}</small></li>`
      ).join("") || "<li class=\"empty\">还未选择落点。</li>";
    };
    form.querySelectorAll(".zone-pick input").forEach(box => {
      box.onchange = () => {
        if (box.checked) {
          if (!picked.includes(box.value)) picked.push(box.value);
        } else {
          const at = picked.indexOf(box.value);
          if (at >= 0) picked.splice(at, 1);
        }
        renderSequence();
      };
    });
    renderSequence();
    form.onsubmit = event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(form));
      if (!picked.length) {
        flash(form, "请按练球顺序至少勾选一个落点。", "error");
        return;
      }
      action(event.submitter, form, async () => {
        await submitPlan({...data, zones: [...picked]});
        day = data.lesson_date;
        await draw();
      });
    };
  }

  await draw();
}
