/* CampusIQ PoC one-page demo: role picker, question box, answer with citations,
   citation link opens the PDF at the cited page; transcript check reads the file
   as an ArrayBuffer and posts it as the raw body. */
const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

$("askBtn").addEventListener("click", ask);
$("question").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) ask(); });

async function ask() {
  const question = $("question").value.trim();
  const role = $("role").value;
  if (!question) return;
  $("askBtn").disabled = true;
  $("answer").textContent = "Thinking...";
  $("status").innerHTML = ""; $("cites").innerHTML = ""; $("meta").textContent = "";
  try {
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, role }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    $("answer").textContent = data.answer || "";
    const badgeClass = data.abstained ? "warn" : "ok";
    $("status").innerHTML =
      `<span class="badge ${badgeClass}">${data.abstained ? "insufficient evidence" : "validated"}</span>` +
      `<span class="badge">${esc(data.validation_status)}</span>` +
      `<span class="badge">role: ${esc(data.role)}</span>` +
      (data.regenerated ? `<span class="badge warn">regenerated once</span>` : "");
    const box = $("cites");
    (data.citations || []).forEach((c, i) => {
      const div = document.createElement("div");
      div.className = "cite";
      const a = document.createElement("a");
      a.href = `/citations/${c.chunk_id}?role=${encodeURIComponent(role)}`;
      a.target = "_blank"; a.rel = "noopener";
      a.textContent = `[${i + 1}] ${c.document_title} - p. ${c.page}`;
      const p = document.createElement("div");
      p.style.marginTop = "4px";
      p.textContent = (c.passage || "").slice(0, 320) + ((c.passage || "").length > 320 ? "..." : "");
      div.appendChild(a); div.appendChild(p);
      box.appendChild(div);
    });
    const t = data.timings || {};
    $("meta").textContent =
      `mode ${data.provider}/${data.model} | total ${t.total_ms} ms | retrieval ${t.retrieve_total_ms} ms ` +
      `| llm ${t.llm_ms ?? "-"} ms | ttft ${t.ttft_ms ?? "-"} ms | best_sim ${data.best_semantic_sim}`;
  } catch (err) {
    $("answer").textContent = "Error: " + err.message;
  } finally {
    $("askBtn").disabled = false;
  }
}

/* Open a citation: fetch the passage metadata, then open the PDF at the cited page. */
document.addEventListener("click", async (ev) => {
  const a = ev.target.closest && ev.target.closest(".cite a");
  if (!a) return;
  ev.preventDefault();
  const url = new URL(a.href, window.location.origin);
  try {
    const res = await fetch(url.toString());
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      alert(res.status === 403 ? "403 Forbidden - this source is not available for this role." : (body.detail || "Not available"));
      return;
    }
    const meta = await res.json();
    window.open(meta.pdf_url, "_blank", "noopener");
  } catch (err) {
    alert("Error: " + err.message);
  }
});

$("trBtn").addEventListener("click", async () => {
  const f = $("trFile").files[0];
  if (!f) { $("trOut").textContent = "Choose a transcript PDF first."; return; }
  $("trOut").textContent = "Checking...";
  try {
    const buf = await f.arrayBuffer();
    const res = await fetch("/transcript/check", {
      method: "POST",
      headers: { "Content-Type": "application/pdf" },
      body: buf,                         // raw bytes in memory, not multipart
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || ("HTTP " + res.status));
    let html = `<div class="meta">rows parsed: <b>${data.rows_parsed}</b> | printed CGPA ${data.printed_cumulative_gpa} ` +
      `vs computed ${data.computed_cumulative_gpa} | earned credits ${data.printed_total_earned_credits} vs ${data.computed_earned_credits} | ` +
      (data.flagged ? `<span class="flag">${data.mismatch_count} mismatch flagged</span>` : `<span class="ok">no mismatch</span>`) + `</div>`;
    html += "<table><tr><th>Term</th><th>Course</th><th>Title</th><th>Cr</th><th>Grade</th></tr>";
    data.rows.forEach((r) => {
      html += `<tr><td>${esc(r.term)}</td><td>${esc(r.code)}</td><td>${esc(r.title)}</td><td>${r.credits}</td><td>${esc(r.grade)}</td></tr>`;
    });
    html += "</table>";
    (data.mismatches || []).forEach((m) => {
      html += `<div class="meta flag">Mismatch: ${esc(m.field)}${m.term ? " (" + esc(m.term) + ")" : ""} - printed ${m.printed}, computed ${m.computed}</div>`;
    });
    $("trOut").innerHTML = html;
  } catch (err) {
    $("trOut").textContent = "Error: " + err.message;
  }
});
