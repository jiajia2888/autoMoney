(() => {
  const form = document.querySelector('#login-form');
  const error = document.querySelector('#login-error');
  const field = document.querySelector('#login-key');
  const button = form.querySelector('button');
  const requested = new URLSearchParams(location.search).get('next') || '/xhs#accounts';
  const next = requested.startsWith('/') && !requested.startsWith('//') && !requested.includes('\\') ? requested : '/xhs#accounts';
  form.onsubmit = async event => {
    event.preventDefault(); error.textContent = ''; button.disabled = true; button.textContent = '正在连接…';
    try {
      const response = await fetch('/auth/login', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:field.value.trim()})});
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '请检查登录 Key');
      field.value = ''; sessionStorage.clear(); location.replace(next);
    } catch (failure) { error.textContent = failure.message || '无法连接工作台，请稍后重试'; }
    finally { button.disabled = false; button.textContent = '进入工作空间 →'; }
  };
})();
