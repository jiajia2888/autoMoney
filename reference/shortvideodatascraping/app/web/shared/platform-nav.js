(() => {
  const container = document.getElementById('platform-nav');
  if (!container) return;
  const platforms = [
    ['/', '微信视频号'], ['/xhs', '小红书'], ['/douyin', '抖音'],
    ['/kuaishou', '快手'], ['/bilibili', '哔哩哔哩'],
  ];
  const current = location.pathname.replace(/\/$/, '') || '/';
  for (const [path, label] of platforms) {
    const link = document.createElement('a');
    link.href = path;
    link.textContent = label;
    if (current === path) link.setAttribute('aria-current', 'page');
    container.append(link);
  }
})();
