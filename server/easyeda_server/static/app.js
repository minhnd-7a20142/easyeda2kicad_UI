const csrf = document.querySelector('meta[name="csrf-token"]').content;
const results = document.getElementById('results');
const notice = document.getElementById('notice');

function showNotice(message, error = false) {
  notice.textContent = message;
  notice.className = error ? 'notice error' : 'notice';
  notice.hidden = !message;
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf, ...(options.headers || {})}
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.message || payload.description || `HTTP ${response.status}`);
  return payload;
}

function td(text) {
  const cell = document.createElement('td');
  cell.textContent = text ?? '';
  return cell;
}

document.getElementById('search-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = document.getElementById('search-button');
  button.disabled = true;
  showNotice('Đang tìm trên EasyEDA…');
  try {
    const data = await api('/api/search', {method: 'POST', body: JSON.stringify({query: document.getElementById('query').value})});
    results.replaceChildren();
    if (!data.results.length) {
      const row = results.insertRow();
      const cell = td('Không tìm thấy linh kiện.');
      cell.colSpan = 5;
      cell.className = 'empty';
      row.append(cell);
    }
    for (const item of data.results) {
      const row = document.createElement('tr');
      row.append(td(item.lcsc), td(item.mpn), td(item.manufacturer), td(item.package));
      const action = td('');
      const importButton = document.createElement('button');
      importButton.textContent = 'Import';
      importButton.className = 'small';
      importButton.addEventListener('click', () => importPart(item.lcsc, importButton));
      action.append(importButton);
      row.append(action);
      results.append(row);
    }
    showNotice(`Tìm thấy ${data.results.length} kết quả.`);
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    button.disabled = false;
  }
});

async function importPart(lcsc, button) {
  button.disabled = true;
  try {
    const data = await api('/api/import', {
      method: 'POST',
      body: JSON.stringify({
        lcsc,
        duplicate_mode: document.getElementById('duplicate-mode').value,
        include_3d: document.getElementById('include-3d').checked
      })
    });
    showNotice(`Đã xếp ${lcsc} vào hàng đợi (job #${data.job_id}).`);
    await loadJobs();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    button.disabled = false;
  }
}

async function loadJobs() {
  const target = document.getElementById('jobs');
  try {
    const response = await fetch('/api/jobs');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    target.replaceChildren();
    if (!data.jobs.length) {
      const row = target.insertRow();
      const cell = td('Chưa có job.');
      cell.colSpan = 5;
      cell.className = 'empty';
      row.append(cell);
    }
    for (const job of data.jobs) {
      const row = document.createElement('tr');
      const status = td('');
      const dot = document.createElement('span');
      dot.classList.add('status', ['queued', 'running', 'completed', 'failed'].includes(job.status) ? job.status : 'unknown');
      status.append(dot, document.createTextNode(job.status));
      row.append(td(job.id), td(job.lcsc), status, td(job.message), td(job.updated_at));
      target.append(row);
    }
  } catch (error) {
    showNotice(`Không tải được lịch sử: ${error.message}`, true);
  }
}

document.getElementById('refresh-jobs').addEventListener('click', loadJobs);
loadJobs();
setInterval(loadJobs, 5000);
