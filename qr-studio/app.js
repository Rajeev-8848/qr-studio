const TYPES = {
  url:   { label: "Website URL",   placeholder: "https://example.com",  hint: "" },
  text:  { label: "Text",          placeholder: "Type or paste your text", hint: "Up to 1000 characters." },
  email: { label: "Email address", placeholder: "name@example.com",     hint: "Scanning opens a new email to this address." },
  phone: { label: "Phone number",  placeholder: "+1 555 123 4567",      hint: "Scanning offers to call this number." },
};
const $ = (id) => document.getElementById(id);
const els = {
  typeButtons: document.querySelectorAll(".seg"),
  input: $("contentInput"),
  textarea: $("contentText"),
  label: $("contentLabel"),
  hint: $("contentHint"),
  fg: $("fgColor"), fgValue: $("fgValue"),
  bg: $("bgColor"), bgValue: $("bgValue"),
  size: $("sizeSelect"),
  ec: $("ecSelect"),
  generate: $("generateBtn"),
  empty: $("emptyState"),
  image: $("qrImage"),
  desc: $("previewDesc"),
  downloadPng: $("downloadPng"),
  downloadSvg: $("downloadSvg"),
  copy: $("copyBtn"),
  list: $("historyList"),
  emptyList: $("emptyList"),
  toast: $("toast"),
  navToggle: $("navToggle"),
  navLinks: $("navLinks"),
};
let currentType = "url";
let currentItem = null;
let toastTimer = null;
function activeField() {
  return currentType === "text" ? els.textarea : els.input;
}
function showToast(message, isError = false) {
  els.toast.textContent = message;
  els.toast.className = "toast" + (isError ? " error" : "");
  els.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { els.toast.hidden = true; }, 3500);
}
function formatDate(iso) {
  return new Date(iso).toLocaleString(undefined, {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
  });
}
function displayContent(item) {
  return item.content.replace(/^(mailto:|tel:)/, "");
}
const TYPE_NAMES = { url: "URL", text: "Text", email: "Email", phone: "Phone" };
function setType(type) {
  currentType = type;
  const config = TYPES[type];
  els.typeButtons.forEach((button) => {
    const active = button.dataset.type === type;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active);
  });
  els.textarea.hidden = type !== "text";
  els.input.hidden = type === "text";
  els.input.type = type === "email" ? "email" : type === "phone" ? "tel" : "text";
  const field = activeField();
  field.placeholder = config.placeholder;
  field.classList.remove("invalid");
  els.label.textContent = config.label;
  els.label.htmlFor = field.id;
  els.hint.textContent = config.hint;
}
els.typeButtons.forEach((button) => {
  button.addEventListener("click", () => setType(button.dataset.type));
});
els.fg.addEventListener("input", () => { els.fgValue.textContent = els.fg.value.toUpperCase(); });
els.bg.addEventListener("input", () => { els.bgValue.textContent = els.bg.value.toUpperCase(); });
async function generate() {
  const field = activeField();
  field.classList.remove("invalid");
  if (!field.value.trim()) {
    field.classList.add("invalid");
    field.focus();
    showToast("Please enter some content first.", true);
    return;
  }
  els.generate.disabled = true;
  els.generate.textContent = "Generating…";
  try {
    const response = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        type: currentType,
        content: field.value,
        fg: els.fg.value,
        bg: els.bg.value,
        size: Number(els.size.value),
        ec: els.ec.value,
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      field.classList.add("invalid");
      showToast(data.error || "Something went wrong. Please try again.", true);
      return;
    }
    showPreview(data.item);
    await loadHistory();
    showToast("QR code generated.");
  } catch (error) {
    showToast("Could not reach the server. Is the app running?", true);
  } finally {
    els.generate.disabled = false;
    els.generate.textContent = "Generate QR code";
  }
}
els.generate.addEventListener("click", generate);
els.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter") generate();
});
function showPreview(item) {
  currentItem = item;
   els.image.src = item.png_url + "?t=" + item.id;
  els.image.hidden = false;
  els.empty.hidden = true;
  els.desc.textContent = `${TYPE_NAMES[item.type]} QR code · ${item.size} × ${item.size} px · ` +
    `error correction ${item.ec}`;
  [els.downloadPng, els.downloadSvg, els.copy].forEach((button) => { button.disabled = false; });
}
function download(url) {
  window.location.href = url + "?download=1";
}
els.downloadPng.addEventListener("click", () => currentItem && download(currentItem.png_url));
els.downloadSvg.addEventListener("click", () => currentItem && download(currentItem.svg_url));
els.copy.addEventListener("click", async () => {
  if (!currentItem) return;
  const text = currentItem.content;
  try {
    await navigator.clipboard.writeText(text);
    showToast("Content copied to clipboard.");
  } catch (error) {
    const temp = document.createElement("textarea");
    temp.value = text;
    document.body.appendChild(temp);
    temp.select();
    const copied = document.execCommand("copy");
    temp.remove();
    showToast(copied ? "Content copied to clipboard." : "Could not copy. Please copy it manually.", !copied);
  }
});
function renderHistory(items) {
  els.list.innerHTML = "";
  els.emptyList.hidden = items.length > 0;
  items.forEach((item) => {
    const li = document.createElement("li");
    li.className = "item";
    const img = document.createElement("img");
    img.src = item.png_url;
    img.alt = "QR code preview";
    img.loading = "lazy";
    const info = document.createElement("div");
    info.className = "item-info";
    const content = document.createElement("div");
    content.className = "item-content";
    content.textContent = displayContent(item);   // textContent keeps user input safe
    content.title = displayContent(item);
    const meta = document.createElement("div");
    meta.className = "item-meta";
    meta.textContent = `${TYPE_NAMES[item.type]} · ${formatDate(item.created)}`;
    info.append(content, meta);
    const actions = document.createElement("div");
    actions.className = "item-actions";
    actions.append(
      makeButton("View", () => {
        showPreview(item);
        document.getElementById("generator").scrollIntoView();
      }),
      makeButton("PNG", () => download(item.png_url)),
      makeButton("SVG", () => download(item.svg_url)),
    );
    li.append(img, info, actions);
    els.list.appendChild(li);
  });
}
function makeButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn small-btn";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}
async function loadHistory() {
  try {
    const response = await fetch("/api/history");
    const data = await response.json();
    renderHistory(data.items);
  } catch (error) {
    showToast("Could not load recent QR codes.", true);
  }
}
els.navToggle.addEventListener("click", () => {
  const open = els.navLinks.classList.toggle("open");
  els.navToggle.setAttribute("aria-expanded", open);
});
els.navLinks.querySelectorAll("a").forEach((link) => {
  link.addEventListener("click", () => {
    els.navLinks.classList.remove("open");
    els.navToggle.setAttribute("aria-expanded", false);
  });
});
setType("url");
loadHistory();