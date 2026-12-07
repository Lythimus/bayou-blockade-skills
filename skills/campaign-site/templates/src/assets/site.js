// Copy buttons and live mailto links. The page works without this file: the textarea
// can be copied by hand and each mailto link carries the unedited sample comment.

function flagCopied(button) {
  button.setAttribute("data-copied", "");
  setTimeout(() => button.removeAttribute("data-copied"), 2500);
}

async function copyText(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    flagCopied(button);
  } catch {
    // Clipboard API is unavailable on plain http and in some in-app browsers (Nextdoor,
    // Facebook). Fall back to execCommand on a selection; if that fails too, the text is
    // left selected in its box so a long-press copy works.
    const box = document.getElementById(button.dataset.copy);
    const target = box ?? Object.assign(document.createElement("textarea"), { value: text });
    if (!box) { target.style.position = "fixed"; target.style.opacity = "0"; document.body.append(target); }
    target.focus();
    target.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    if (!box) target.remove();
    if (ok) flagCopied(button);
  }
}

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-copy], [data-copy-text]");
  if (!b) return;
  const text = b.dataset.copyText ?? document.getElementById(b.dataset.copy)?.value ?? "";
  copyText(text, b);
});

// Keep each "Email this comment" link in step with what the reader typed.
document.querySelectorAll("[data-mailto-for]").forEach((link) => {
  const box = document.getElementById(link.dataset.mailtoFor);
  if (!box) return;
  const update = () => {
    link.href = "mailto:" + link.dataset.to +
      "?subject=" + encodeURIComponent(link.dataset.subject) +
      "&body=" + encodeURIComponent(box.value);
  };
  box.addEventListener("input", update);
});

// Meeting clips: the poster is a local image and a plain link to YouTube, so nothing loads from
// Google until the reader asks. Clicking swaps in the youtube-nocookie player in place.
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-youtube]");
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
  e.preventDefault();
  const id = encodeURIComponent(a.dataset.youtube);
  const frame = Object.assign(document.createElement("iframe"), {
    src: `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&rel=0&playsinline=1`,
    title: a.querySelector("img")?.alt || "Meeting clip",
    allow: "autoplay; encrypted-media; picture-in-picture; fullscreen",
  });
  frame.setAttribute("allowfullscreen", "");
  a.replaceChildren(frame);
  a.removeAttribute("href");
});
