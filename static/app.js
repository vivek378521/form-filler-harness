const el = id => document.getElementById(id);
let currentRunId = null;
let savedContext = '';
async function request(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.error || data.detail || `Request failed (${res.status})`);
  }
  return res.json();
}
function showProfile(profile) {
  el('resumeName').textContent = profile.documents.resume || 'No résumé saved';
  el('coverName').textContent = profile.documents.cover || 'No cover letter saved';
  savedContext = profile.context;
  el('context').value = savedContext;
  showMemory(profile.answers);
}
function showMemory(answers) {
  el('memory').replaceChildren();
  for (const [question, answer] of Object.entries(answers)) {
    const label = document.createElement('label');
    const input = document.createElement('textarea');
    input.value = answer;
    label.textContent = question;
    label.append(input);
    const update = document.createElement('button');
    update.textContent = 'Update answer';
    const forget = document.createElement('button');
    forget.textContent = 'Forget';
    async function change(value) {
      try {
        const profile = await request('/api/profile/answers', {
          method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({[question]:value})
        });
        showMemory(profile.answers);
        el('profileStatus').textContent = 'Remembered answers updated';
      } catch (e) { el('profileStatus').textContent = e.message; }
    }
    update.onclick = () => change(input.value);
    forget.onclick = () => change('');
    el('memory').append(label,update,forget);
  }
  if (!el('memory').children.length) el('memory').textContent = 'No answers saved yet.';
}
async function saveProfile() {
  const fd = new FormData();
  fd.append('context', el('context').value);
  if (el('resume').files.length) fd.append('resume_file', el('resume').files[0]);
  if (el('cover').files.length) fd.append('cover_letter_file', el('cover').files[0]);
  el('saveProfile').disabled = true;
  try {
    showProfile(await request('/api/profile', {method:'POST',body:fd}));
    el('resume').value = el('cover').value = '';
    el('profileStatus').textContent = 'Saved on this computer';
    return true;
  } catch (e) {
    el('profileStatus').textContent = e.message;
    return false;
  } finally { el('saveProfile').disabled = false; }
}
el('inspectBtn').disabled = true;
request('/api/profile').then(profile => {
  showProfile(profile);
  el('inspectBtn').disabled = el('saveProfile').disabled = false;
}).catch(() => {el('profileStatus').textContent = 'Profile unavailable. Restart the app and reload this page.';});

function showQuestions(plan, fields) {
  el('help').replaceChildren();
  for (const missing of plan.unresolved) {
    const f = fields.find(field => field.selector === missing.selector);
    if (!f) continue;
    const options = f.type === 'select' ? f.options.map(o => [o.value,o.label]) :
      f.type === 'file' ? [['RESUME','Résumé'],['COVER_LETTER','Cover letter']] :
      f.type === 'checkbox' ? [['yes','Yes'],['no','No']] : f.type === 'radio' ? [['yes','Yes']] : null;
    const input = document.createElement(options ? 'select' : 'textarea');
    if (options) {
      input.add(new Option('Choose an answer',''));
      for (const [value,label] of options) input.add(new Option(label,value));
    } else input.rows = f.tag === 'textarea' ? 3 : 1;
    input.id = 'answer-' + el('help').children.length;
    input.dataset.selector = f.selector;
    const label = document.createElement('label');
    label.htmlFor = input.id;
    label.textContent = f.labels[0] || f.name || missing.reason;
    el('help').append(label,input);
  }
  el('helpBox').hidden = !el('help').children.length;
}
let currentFields = [];
function updateRunOptions() {
  const submit = el('doSubmit').checked;
  el('pauseReview').disabled = submit;
  el('runBtn').textContent = submit ? 'Fill and submit' : 'Fill Form (for review)';
  el('runHint').textContent = submit ? 'The harness will click the submit button.' :
    el('pauseReview').checked ? 'Review the application in Chromium before you submit.' :
    'The browser will close after the screenshot.';
}
el('doSubmit').onchange = el('pauseReview').onchange = updateRunOptions;

function displayPlan(plan, fields, title, sample) {
  currentFields = fields;
  el('planCard').style.display = 'block';
  el('plannerPill').textContent = sample ? 'Local sample' : plan.model_used || plan.planner || 'plan';
  el('planMeta').textContent = (title || 'Form') + ' · ' + plan.actions.length + ' planned actions';
  el('planOut').textContent = JSON.stringify(plan, null, 2);
  el('fieldsOut').textContent = JSON.stringify(fields, null, 2);
  el('doSubmit').checked = false;
  el('doSubmit').disabled = sample;
  el('pauseReview').checked = true;
  updateRunOptions();
  showQuestions(plan, fields);
  el('planCard').scrollIntoView({block:'start', behavior:'smooth'});
}

async function restoreRun() {
  const id = new URLSearchParams(location.search).get('run');
  if (!id) return;
  try {
    const saved = await request('/api/runs/' + encodeURIComponent(id));
    const meta = saved['meta.json'];
    const schema = saved['form_schema.json'];
    currentRunId = id;
    if (!meta.sample) el('url').value = meta.url;
    displayPlan(saved['fill_plan.json'], schema.fields, schema.title, !!meta.sample);
  } catch (e) { el('status').textContent = e.message; }
}
restoreRun();

function busy(value) {
  for (const id of ['inspectBtn', 'sampleBtn', 'runBtn']) el(id).disabled = value;
}

async function inspectForm(sample = false) {
  const status = el(sample ? 'sampleStatus' : 'status');
  el('status').textContent = el('sampleStatus').textContent = '';
  if (!sample && (!el('url').value.trim() || !el('url').reportValidity())) {
    status.textContent = 'Enter the form URL first.';
    el('url').focus();
    return;
  }
  busy(true);
  currentRunId = null;
  el('planCard').style.display = 'none';
  el('resultCard').hidden = true;
  status.textContent = 'Inspecting form and preparing answers…';
  const fd = new FormData();
  try {
    if (sample) {
      fd.append('sample', 'true');
    } else {
      fd.append('url', el('url').value);
      fd.append('profile_folder', el('profile').value);
      fd.append('model', el('model').value);
      fd.append('base_url', el('baseUrl').value);
      fd.append('api_key', el('apiKey').value);
      fd.append('use_llm', el('useLlm').checked);
      if (el('context').value !== savedContext || el('resume').files.length || el('cover').files.length) {
        if (!await saveProfile()) throw new Error('Could not save profile changes.');
      }
    }
    const data = await request('/api/inspect', {method:'POST', body:fd});
    currentRunId = data.run_id;
    displayPlan(data.plan, data.fields, data.title, data.sample);
    status.textContent = data.planner_error || 'Plan ready for review.';
    history.replaceState(null, '', '?run=' + encodeURIComponent(currentRunId));
  } catch (e) {
    status.textContent = 'Error: ' + e.message;
  } finally {
    busy(false);
  }
}

async function runPlan() {
  if (!currentRunId) return alert('Inspect first');
  if (el('doSubmit').checked && !confirm('Fill this application and click submit?')) return;
  busy(true);
  el('resultCard').hidden = false;
  el('resultCard').scrollIntoView({block:'nearest'});
  document.getElementById('resultOut').textContent = 'Running... (a browser window may open)';
  const fd = new FormData();
  fd.append('run_id', currentRunId);
  fd.append('submit', document.getElementById('doSubmit').checked ? 'true' : 'false');
  fd.append('headless', 'false');
  fd.append('pause_for_review', document.getElementById('pauseReview').checked ? 'true' : 'false');
  fd.append('keep_open_ms', document.getElementById('pauseReview').checked ? '300000' : '0');
  try {
    const answers = Object.fromEntries([...el('help').querySelectorAll('[data-selector]')]
      .filter(input => input.value.trim()).map(input => [input.dataset.selector,input.value]));
    if (Object.keys(answers).length) {
      const plan = await request('/api/runs/' + currentRunId + '/answers', {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(answers)
      });
      el('planOut').textContent = JSON.stringify(plan,null,2);
      el('planMeta').textContent = plan.actions.length + ' fields ready to fill';
      showQuestions(plan,currentFields);
      const profile = await request('/api/profile');
      showMemory(profile.answers);
    }
    const data = await request('/api/run', { method:'POST', body:fd });
    document.getElementById('resultOut').textContent = data.message || (data.submitted ? 'Clicked submit. Check the application for confirmation.' : data.submit_error || JSON.stringify(data, null, 2));
  } catch (e) {
    document.getElementById('resultOut').textContent = 'Error: ' + e.message;
  } finally {
    busy(false);
  }
}
