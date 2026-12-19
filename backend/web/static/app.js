let importTimer = null;
let importPct = 0;
let videoTimer = null;
let videoPct = 0;

const importForm = document.getElementById('import-form');
const importButton = document.getElementById('import-button');
const importPanel = document.getElementById('import-progress');
const importBar = document.getElementById('import-bar');
const importPctNode = document.getElementById('import-pct');
const importStatus = document.getElementById('import-status');
const importOutput = document.getElementById('import-output');
const episodeSelect = document.getElementById('episode-select');
const videoButton = document.getElementById('video-button');
const videoPanel = document.getElementById('video-progress');
const videoBar = document.getElementById('video-bar');
const videoPctNode = document.getElementById('video-pct');
const videoStatus = document.getElementById('video-status');
const videoOutput = document.getElementById('video-output');
const historyRefresh = document.getElementById('history-refresh');
const historySummary = document.getElementById('history-summary');
const historyList = document.getElementById('history-list');
const historyOutput = document.getElementById('history-output');

function clamp(value) {
  return Math.max(0, Math.min(100, Math.round(value)));
}

function setImportProgress(value, message) {
  importPct = clamp(value);
  importBar.style.width = importPct + '%';
  importPctNode.textContent = importPct + '%';
  if (message) importStatus.textContent = message;
}

function setVideoProgress(value, message) {
  videoPct = clamp(value);
  videoBar.style.width = videoPct + '%';
  videoPctNode.textContent = videoPct + '%';
  if (message) videoStatus.textContent = message;
}

function stopImportTimer() {
  if (importTimer) {
    clearInterval(importTimer);
    importTimer = null;
  }
}

function stopVideoTimer() {
  if (videoTimer) {
    clearInterval(videoTimer);
    videoTimer = null;
  }
}

async function errorMessage(response) {
  try {
    const payload = await response.json();
    if (payload && (payload.error || payload.detail)) return String(payload.error || payload.detail);
  } catch (error) {
    // Fall back to the HTTP status when the body is not JSON.
  }
  return String(response.status);
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

function failImport(message) {
  stopImportTimer();
  importButton.disabled = false;
  setImportProgress(importPct, '出错');
  importOutput.textContent = '错误：' + message;
}

function failVideo(message) {
  stopVideoTimer();
  videoButton.disabled = false;
  setVideoProgress(videoPct, '出错');
  videoOutput.textContent = '错误：' + message;
}

async function pollImport(taskId) {
  try {
    const state = await requestJson('/api/task/' + taskId);
    setImportProgress(state.progress || 0, state.message || '');
    if (state.status === 'done') {
      stopImportTimer();
      importButton.disabled = false;
      setImportProgress(100, '完成');
      importOutput.textContent = JSON.stringify(state.result, null, 2);
    } else if (state.status === 'error') {
      failImport(state.error || '未知错误');
    }
  } catch (error) {
    failImport('无法获取任务进度（' + error.message + '），请重试');
  }
}

importForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  stopImportTimer();
  importButton.disabled = true;
  importOutput.textContent = '';
  importPanel.style.display = 'block';
  setImportProgress(0, '正在上传文件…');
  try {
    const payload = await requestJson('/api/import', {method: 'POST', body: new FormData(importForm)});
    importTimer = setInterval(() => pollImport(payload.task_id), 700);
    pollImport(payload.task_id);
  } catch (error) {
    failImport(error.message);
  }
});

async function loadEpisodes() {
  try {
    const episodes = await requestJson('/api/episodes');
    episodeSelect.innerHTML = episodes.map((episode) => {
      const label = episode.name + (episode.title ? ' · ' + episode.title : '');
      return '<option value="' + episode.name + '">' + label + '</option>';
    }).join('');
    videoOutput.textContent = '选择分集后点击「生产视频」…';
  } catch (error) {
    stopVideoTimer();
    videoButton.disabled = false;
    videoOutput.textContent = '加载分集列表失败：' + error.message;
  }
}

async function pollVideo(taskId) {
  try {
    const state = await requestJson('/api/task/' + taskId);
    setVideoProgress(state.progress || 0, state.message || '');
    if (state.status === 'done') {
      stopVideoTimer();
      videoButton.disabled = false;
      setVideoProgress(100, '完成');
      const video = (state.result && state.result.video) || '';
      videoOutput.textContent = '成片：' + video + '\n' + JSON.stringify(state.result, null, 2);
    } else if (state.status === 'error') {
      failVideo(state.error || '未知错误');
    }
  } catch (error) {
    failVideo('无法获取任务进度（' + error.message + '），请重试');
  }
}

videoButton.addEventListener('click', async () => {
  if (!episodeSelect.value) {
    videoOutput.textContent = '请先选择分集';
    return;
  }
  stopVideoTimer();
  videoButton.disabled = true;
  videoOutput.textContent = '';
  videoPanel.style.display = 'block';
  setVideoProgress(0, '正在提交任务…');
  try {
    const form = new FormData();
    form.append('episode', episodeSelect.value);
    const payload = await requestJson('/api/video', {method: 'POST', body: form});
    videoTimer = setInterval(() => pollVideo(payload.task_id), 800);
    pollVideo(payload.task_id);
  } catch (error) {
    failVideo(error.message);
  }
});

const TERMINAL_STATES = ['succeeded', 'failed', 'interrupted'];

async function taskAction(taskId, method, url) {
  try {
    await requestJson(url, {method});
    historyOutput.textContent = (method === 'DELETE' ? '已删除 ' : '已取消 ') + taskId.slice(0, 8);
    await loadHistory();
  } catch (error) {
    historyOutput.textContent = '操作失败：' + error.message;
  }
}

async function loadHistory() {
  try {
    const [tasks, summary] = await Promise.all([
      requestJson('/api/tasks?limit=20'),
      requestJson('/api/tasks/summary'),
    ]);
    historySummary.textContent = '总数 ' + summary.states.total + '，排队 ' + summary.states.queued
      + '，运行 ' + summary.states.running;
    historyList.innerHTML = '';
    tasks.forEach((task) => {
      const item = document.createElement('li');
      const label = document.createElement('span');
      label.textContent = task.task_id.slice(0, 8) + ' · ' + task.kind + ' · ' + task.status
        + ' · ' + (task.message || '');
      item.appendChild(label);
      if (task.state === 'queued') {
        const cancel = document.createElement('button');
        cancel.textContent = '取消';
        cancel.addEventListener('click', () => taskAction(
          task.task_id, 'POST', '/api/task/' + task.task_id + '/cancel'));
        item.appendChild(cancel);
      } else if (TERMINAL_STATES.includes(task.state)) {
        const remove = document.createElement('button');
        remove.textContent = '删除';
        remove.addEventListener('click', () => taskAction(
          task.task_id, 'DELETE', '/api/task/' + task.task_id));
        item.appendChild(remove);
      }
      historyList.appendChild(item);
    });
    historyOutput.textContent = tasks.length ? '共 ' + tasks.length + ' 条任务记录' : '暂无任务记录';
  } catch (error) {
    historyOutput.textContent = '加载任务历史失败：' + error.message;
  }
}

historyRefresh.addEventListener('click', loadHistory);

loadEpisodes();
loadHistory();
