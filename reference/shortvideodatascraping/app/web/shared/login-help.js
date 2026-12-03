(() => {
  const steps=[['下载并运行本机助手','下载 Windows EXE，双击运行。助手使用本机 Edge 或 Chrome，无需安装 Python 或浏览器扩展。'],['启用网页唤起','在助手中点击“启用网页唤起”，看到已准备好后回到工作台。此步骤首次使用完成一次即可。'],['从账号池开始本机登录','在抖音、小红书或快手的账号卡片点击“本机辅助登录”，允许打开集流助手，然后在打开的浏览器中完成登录和验证。网页会显示上传与服务器检测结果。']];
  let current=0;const $=s=>document.querySelector(s);
  function render(){$('#help-step-count').textContent='本机助手 · '+(current+1)+' / 3';$('#help-step-title').textContent=steps[current][0];$('#help-step-text').textContent=steps[current][1];$('#help-download').hidden=current!==0;$('#help-prev').disabled=current===0;$('#help-next').hidden=current===2;}
  $('#help-prev').onclick=()=>{current--;render();};$('#help-next').onclick=()=>{current++;render();};render();
})();
