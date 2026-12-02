const $ = (id) => document.getElementById(id);

try {
  const theme = localStorage.getItem('julong.sandbox.theme');
  if (theme === 'classic' || theme === 'cyber') {
    document.body.dataset.theme = theme;
  }
} catch {
  // Storage may be disabled in private mode.
}

const form = $('door-form');
const input = $('door-password');
const eye = $('door-eye');
const errEl = $('door-error');
const submit = $('door-submit');

eye.addEventListener('click', () => {
  const shown = input.type === 'text';
  input.type = shown ? 'password' : 'text';
  eye.setAttribute('aria-pressed', String(!shown));
  eye.setAttribute('aria-label', shown ? '显示密码' : '隐藏密码');
  input.focus({ preventScroll: true });
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const password = input.value;
  if (!password) return;
  submit.disabled = true;
  errEl.hidden = true;
  errEl.textContent = '';
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Home-Panel': '1' },
      body: JSON.stringify({ password }),
    });
    const body = await res.json().catch(() => ({}));
    if (res.ok) {
      location.replace(location.pathname + location.search + location.hash);
      return;
    }
    errEl.textContent = body.error || '入户验证失败，请重试';
    errEl.hidden = false;
    input.select();
  } catch {
    errEl.textContent = '连接失败，请稍后再试';
    errEl.hidden = false;
  } finally {
    submit.disabled = false;
  }
});
