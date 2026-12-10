/* Fragment tokens are not sent in HTTP requests or Referer headers. */
(() => {
  const raw = location.hash.slice(1);
  if (!raw) return;
  history.replaceState(null, "", location.pathname);
  const token = document.querySelector('input[name="token"]');
  if (token && /^[A-Za-z0-9_-]{43}$/.test(raw)) token.value = raw;
})();
