"""The web page behind David's Excel button. Teams bots can't send or receive files in a group chat."""

from __future__ import annotations

from html import escape

SCRIPT = """
const box = document.getElementById("box"), input = document.getElementById("file"), out = document.getElementById("out");
async function send(file) {
  if (!file) return;
  out.className = ""; out.textContent = "Reading " + file.name + "...";
  try {
    const r = await fetch(location.pathname, {method: "POST", body: file, headers: {"Content-Type": "application/octet-stream"}});
    const d = await r.json();
    out.className = r.ok ? "good" : "bad"; out.textContent = d.message || d.error || "Something went wrong. Try again.";
  } catch (e) { out.className = "bad"; out.textContent = "The upload didn't go through. Check the chat before trying again."; }
  input.value = "";
}
input.onchange = () => send(input.files[0]);
box.ondragover = e => { e.preventDefault(); box.className = "over"; };
box.ondragleave = () => { box.className = ""; };
box.ondrop = e => { e.preventDefault(); box.className = ""; send(e.dataTransfer.files[0]); };
"""

STYLE = """
:root{color-scheme:light dark;--bg:#f5f5f7;--card:#fff;--ink:#242424;--soft:#616161;--line:#d1d1d1;--main:#5b5fc7}
@media(prefers-color-scheme:dark){:root{--bg:#1b1a19;--card:#292827;--ink:#fff;--soft:#c8c6c4;--line:#5c5a58;--main:#7f85f5}}
*{box-sizing:border-box}body{margin:0;padding:24px 16px;background:var(--bg);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:520px;margin:0 auto;background:var(--card);border-radius:12px;padding:24px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}p{margin:0;color:var(--soft)}
.go{display:block;text-align:center;background:var(--main);color:#fff;text-decoration:none;font-weight:600;padding:12px;border-radius:8px}
#box{display:block;border:2px dashed var(--line);border-radius:8px;padding:24px 12px;text-align:center;cursor:pointer}
#box.over,#box:focus-within{border-color:var(--main)}#box b{color:var(--main)}
#file{position:absolute;opacity:0;width:1px;height:1px}#out{margin-top:12px;white-space:pre-line}.good{color:#107c41}.bad{color:#d13438}
"""


def page(path: str, nonce: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Roadmap in Excel</title>
<style nonce="{nonce}">{STYLE}</style></head><body><main>
<h1>Roadmap in Excel</h1><p>Fill in owners and dates, then send it back to David.</p>
<h2>1. Download the sheet</h2><a class="go" href="{escape(path)}/download">Download Excel</a>
<h2>2. Edit the yellow columns</h2><p>Pick owners from the list. Add new tasks at the bottom: leave Ticket empty and fill in Goal and Task.</p>
<h2>3. Send it back</h2>
<label id="box"><input id="file" type="file" accept=".xlsx"><b>Choose the edited file</b> or drop it here</label>
<p id="out" role="status"></p>
<h2>What happens next</h2><p>David posts the changes in the chat. Nothing is saved until someone there says yes.</p>
</main><script nonce="{nonce}">{SCRIPT}</script></body></html>"""


GONE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Link expired</title><p>This link has expired. Ask David for the file again.</p></html>"""
