// Tiny, safe Markdown for gundob posts: everything is escaped first, then a few
// marks are turned on: # headings, **bold**, *italic*, `code`, ```code blocks```,
// > quotes, - lists, and [links](https://...).
(function () {
  const esc = s => s.replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function inline(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
      .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<i>$2</i>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" rel="noopener nofollow">$1</a>');
  }
  function md(src) {
    const out = [], blocks = String(src).replace(/\r/g, "").split(/```/);
    blocks.forEach((part, i) => {
      if (i % 2) { out.push("<pre><code>" + esc(part.replace(/^\w*\n/, "")) + "</code></pre>"); return; }
      for (const para of part.split(/\n{2,}/)) {
        const t = para.trim(); if (!t) continue;
        const h = /^(#{1,3})\s+(.*)$/.exec(t);
        if (h && !t.includes("\n")) { const n = h[1].length + 1; out.push(`<h${n}>${inline(h[2])}</h${n}>`); continue; }
        const lines = t.split("\n");
        if (lines.every(l => /^\s*[-*]\s+/.test(l))) { out.push("<ul>" + lines.map(l => "<li>" + inline(l.replace(/^\s*[-*]\s+/, "")) + "</li>").join("") + "</ul>"); continue; }
        if (lines.every(l => l.startsWith(">"))) { out.push("<blockquote>" + inline(lines.map(l => l.replace(/^>\s?/, "")).join("\n")).replace(/\n/g, "<br>") + "</blockquote>"); continue; }
        out.push("<p>" + inline(t).replace(/\n/g, "<br>") + "</p>");
      }
    });
    return out.join("\n");
  }
  window.gundobMd = md;
  window.gundobEsc = esc;
})();
