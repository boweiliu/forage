// The share page's one job: hand the post text to whoever wants it.

const button = document.getElementById("copy-post");
const note = document.getElementById("share-note");

if (button) {
  button.addEventListener("click", async () => {
    const text = button.dataset.post || "";
    try {
      await navigator.clipboard.writeText(text);
      note.textContent = "Copied. Paste it anywhere.";
    } catch {
      note.textContent = text;
    }
  });
}
