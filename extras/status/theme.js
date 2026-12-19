// Apply the saved color scheme before the stylesheet can paint the page.
const root = document.documentElement;
try {
  root.dataset.theme = localStorage.getItem('home-lab-theme') || 'system';
} catch {
  root.dataset.theme = 'system';
}

document.addEventListener('DOMContentLoaded', () => {
  for (const radio of document.querySelectorAll('input[name=theme]')) {
    if (radio.value === root.dataset.theme) radio.checked = true;
    radio.addEventListener('change', () => {
      root.dataset.theme = radio.value;
      try {
        localStorage.setItem('home-lab-theme', radio.value);
      } catch {
        // The override still works for this page when storage is disabled.
      }
    });
  }
});
