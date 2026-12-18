import { appointmentStatus, createApiGateway, createFixtureGateway, validComplaintId } from './service.mjs';

const fixtureMode = new URLSearchParams(location.search).get('mode') !== 'api';
let gateway = fixtureMode ? createFixtureGateway() : null;
const byId = id => document.getElementById(id);
const labels = { en: 'English', hi: 'Hindi / Hinglish' };
let selected = null;
let pending = [];
let queueAvailable = false;
let busy = false;

function readable(value) {
  return value ? value.toLowerCase().replaceAll('_', ' ').replace(/^./, char => char.toUpperCase()) : '';
}

function message(text, error = false) {
  byId('feedback').textContent = text;
  byId('feedback').dataset.error = String(error);
}

function errorMessage(error) {
  return {
    401: 'Staff sign-in is required.',
    403: 'This staff account does not have access.',
    404: error.resource === 'queue' ? 'The staff API did not provide the escalation queue.'
      : 'Complaint unavailable. Check the ID and staff access.',
    409: 'The complaint changed. Review the refreshed details before trying again.',
    422: 'Check the complaint ID or service summary.',
  }[error.status] ?? 'The request could not be completed. Try again.';
}

function queueRow(item, subtitle) {
  const row = document.createElement('li');
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = subtitle ? item.title + ' · ' + subtitle : item.title;
  if (selected?.id === item.id) button.setAttribute('aria-current', 'true');
  button.addEventListener('click', () => run(() => openCase(item.id)));
  row.append(button);
  return row;
}

function render() {
  byId('staff-sign-in').hidden = fixtureMode || Boolean(gateway);
  byId('lookup').hidden = fixtureMode || !gateway;
  byId('refresh').hidden = !gateway;
  byId('fixtures').replaceChildren(...(gateway?.cases ?? []).map(item =>
    queueRow({ id: item.id, title: item.customer }, item.vehicle)));
  byId('escalations').replaceChildren(...pending.map(item =>
    queueRow({ id: item.case.id, title: item.case.customer ?? (readable(item.reason) || item.case.id) },
      labels[item.language] ?? item.language)));
  byId('queue-status').textContent = queueAvailable
    ? (pending.length ? '' : 'No pending escalations.')
    : gateway ? 'Escalation queue unavailable.' : 'Connect to load pending escalations.';
  byId('empty').hidden = Boolean(selected);
  byId('details').hidden = !selected;
  if (!selected) return;

  const handoff = pending.find(item => item.case.id === selected.id);
  const state = selected.state;
  const handoffStatus = handoff ? 'Pending pickup' : readable(selected.handoff_status);
  const status = appointmentStatus({
    ...selected,
    appointment_status: selected.appointment_status ?? handoff?.appointment?.status,
  });
  byId('case-title').textContent = selected.customer ?? 'Complaint';
  byId('case-id').textContent = selected.id;
  byId('case-state').textContent = readable(state);
  byId('description').textContent = selected.description ?? '';
  byId('vehicle').textContent = selected.vehicle ?? 'Details unavailable';
  byId('language').textContent = labels[selected.language] ?? selected.language;
  byId('booking').textContent = [readable(status), selected.booking].filter(Boolean).join(' · ');
  byId('booking-id').textContent = selected.appointment_id ?? '';
  byId('handoff').hidden = state !== 'ESCALATED';
  byId('handoff-status').textContent = handoffStatus || 'Pickup status unavailable';
  byId('handoff-reason').textContent = readable(handoff?.reason ?? selected.escalation_reason);
  byId('handoff-summary').textContent = handoff?.summary ?? selected.escalation_summary ?? '';
  byId('acknowledge').hidden = !(state === 'ESCALATED' && handoff);
  byId('completion').hidden = !(state === 'IN_SERVICE' && selected.appointment_id);
  byId('history').hidden = !selected.history?.length;
  byId('events').replaceChildren(...(selected.history ?? []).map(event => {
    const entry = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = event.title;
    const detail = document.createElement('p');
    detail.textContent = event.detail;
    entry.append(title, detail);
    return entry;
  }));
}

async function openCase(id) {
  selected = null;
  const item = await gateway.get(id);
  if (!validComplaintId(item.id) || item.id !== id || !Number.isInteger(item.version)
      || typeof item.state !== 'string') {
    throw new Error('Unexpected complaint response');
  }
  selected = item;
  byId('summary').value = '';
}

async function refreshQueue() {
  pending = [];
  queueAvailable = false;
  const items = await gateway.pending();
  if (!Array.isArray(items) || items.some(item => !validComplaintId(item?.case?.id))) {
    throw new Error('Unexpected escalation response');
  }
  pending = items;
  queueAvailable = true;
}

async function refresh() {
  const caseId = selected?.id;
  const results = await Promise.allSettled([
    refreshQueue(),
    caseId ? openCase(caseId) : Promise.resolve(),
  ]);
  const failure = results.find(result => result.status === 'rejected');
  if (failure) throw failure.reason;
}

function setBusy(value) {
  busy = value;
  document.querySelector('.case-pane').setAttribute('aria-busy', String(value));
  document.querySelectorAll('button, input, textarea').forEach(control => {
    control.disabled = value;
  });
}

async function run(operation) {
  if (busy) return;
  setBusy(true);
  message('');
  try {
    await operation();
  } catch (error) {
    if (!fixtureMode && (error.status === 401 || error.status === 403)) {
      gateway = null;
      selected = null;
      pending = [];
      queueAvailable = false;
      byId('summary').value = '';
    }
    if (error.status === 409) {
      try {
        await refresh();
      } catch {
        message('The complaint changed and could not be refreshed. Open it again before acting.', true);
        return;
      }
    }
    message(errorMessage(error), true);
  } finally {
    render();
    setBusy(false);
  }
}

byId('mode').textContent = fixtureMode
  ? 'Development fixtures · Synthetic records and actions reset on reload.'
  : 'Staff API · Reload this page to end local staff access.';
byId('fixture-queue').hidden = !fixtureMode;
byId('staff-sign-in').addEventListener('submit', event => {
  event.preventDefault();
  const input = byId('staff-token');
  const token = input.value.trim();
  input.value = '';
  if (!token) return;
  run(async () => {
    gateway = createApiGateway(globalThis.fetch, { staffToken: token });
    try {
      await refreshQueue();
    } catch (error) {
      gateway = null;
      throw error;
    }
  });
});
byId('lookup').addEventListener('submit', event => {
  event.preventDefault();
  const id = byId('complaint-id').value.trim().toLowerCase();
  if (!validComplaintId(id)) {
    message('Enter a valid complaint UUID.', true);
    return;
  }
  run(() => openCase(id));
});
byId('refresh').addEventListener('click', () => run(refresh));
byId('completion').addEventListener('submit', event => {
  event.preventDefault();
  if (selected?.state !== 'IN_SERVICE' || !selected.appointment_id) return;
  const summary = byId('summary').value.trim();
  if (!summary) {
    message('Enter a service summary.', true);
    return;
  }
  run(async () => {
    selected = await gateway.complete(selected, summary);
    byId('summary').value = '';
    message(fixtureMode ? 'Demo service completed. Awaiting customer confirmation.'
      : 'Service completed. Awaiting customer confirmation.');
    byId('feedback').tabIndex = -1;
    byId('feedback').focus();
  });
});
byId('acknowledge').addEventListener('click', () => {
  if (selected?.state !== 'ESCALATED' || !pending.some(item => item.case.id === selected.id)) return;
  run(async () => {
    const handoff = pending.find(item => item.case.id === selected.id);
    const updated = await gateway.acknowledge(selected);
    selected = {
      ...selected,
      ...updated,
      handoff_status: 'ACKNOWLEDGED',
      escalation_reason: selected.escalation_reason ?? handoff.reason,
      escalation_summary: selected.escalation_summary ?? handoff.summary,
      appointment_status: selected.appointment_status ?? handoff.appointment?.status,
    };
    pending = pending.filter(item => item.case.id !== selected.id);
    message(fixtureMode ? 'Demo escalation acknowledged. The complaint remains escalated.'
      : 'Escalation acknowledged. The complaint remains escalated.');
    byId('feedback').tabIndex = -1;
    byId('feedback').focus();
  });
});

if (fixtureMode) {
  run(async () => {
    await refreshQueue();
    await openCase(gateway.cases[0].id);
  });
} else {
  render();
  setBusy(false);
}
