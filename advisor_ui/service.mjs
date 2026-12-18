const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export function validComplaintId(id) {
  return uuid.test(id);
}

export function appointmentStatus(item) {
  if (!item.appointment_id) return 'No appointment';
  if (item.appointment_status) return item.appointment_status;
  return {
    BOOKED: 'Booked',
    IN_SERVICE: 'In service',
    AWAITING_CONFIRMATION: 'Completed',
    CLOSED: 'Completed',
    CANCELLED: 'Cancelled',
  }[item.state] ?? 'Status unavailable';
}

function requestError(status, resource) {
  return Object.assign(new Error('Advisor request failed'), { status, resource });
}

export function createApiGateway(fetchRequest = globalThis.fetch, { staffToken } = {}) {
  const inFlightKeys = new Map();

  async function request(path, payload) {
    const headers = new Headers({ Accept: 'application/json' });
    const options = { method: 'GET', credentials: staffToken ? 'omit' : 'same-origin', headers, redirect: 'error' };
    if (staffToken) headers.set('Authorization', 'Bearer ' + staffToken);
    const signature = payload && JSON.stringify([path, payload]);
    if (signature) {
      if (!inFlightKeys.has(signature)) inFlightKeys.set(signature, crypto.randomUUID());
      headers.set('Idempotency-Key', inFlightKeys.get(signature));
      headers.set('Content-Type', 'application/json');
      options.method = 'POST';
      options.body = JSON.stringify(payload);
    }
    const url = staffToken ? 'http://127.0.0.1:8000' + path : path;
    const response = await fetchRequest(url, options);
    if (!response.ok) {
      if (signature && response.status < 500) inFlightKeys.delete(signature);
      const resource = path === '/v1/handoffs?status=PENDING' ? 'queue' : 'complaint';
      throw requestError(response.status, resource);
    }
    const data = await response.json();
    if (signature) inFlightKeys.delete(signature);
    return data;
  }

  function complaintPath(id) {
    if (!validComplaintId(id)) throw requestError(422);
    return '/v1/complaints/' + id;
  }

  return {
    get: id => request(complaintPath(id)),
    pending: () => request('/v1/handoffs?status=PENDING'),
    complete: (item, summary) => request(complaintPath(item.id) + '/complete-service', {
      appointment_id: item.appointment_id,
      summary: summary.trim(),
      expected_version: item.version,
    }),
    acknowledge: item => request(complaintPath(item.id) + '/acknowledge', {
      expected_version: item.version,
    }),
  };
}

export function createFixtureGateway() {
  const cases = [
    {
      id: 'e7413040-e7f6-4c62-9bfa-000000000001',
      appointment_id: 'bafb6530-69c7-4698-98b1-000000000001',
      version: 4, workflow_revision: 3, state: 'IN_SERVICE', language: 'en',
      customer: 'Avery Demo', vehicle: 'Blue hatchback',
      description: 'Cabin air conditioning blows warm air.',
      booking: 'Air-conditioning inspection',
      history: [
        { title: 'Complaint received', detail: 'Customer reported warm cabin air.' },
        { title: 'Appointment booked', detail: 'Air-conditioning inspection scheduled.' },
        { title: 'Vehicle checked in', detail: 'Service advisor moved the case to in service.' },
      ],
    },
    {
      id: 'e7413040-e7f6-4c62-9bfa-000000000002',
      appointment_id: 'bafb6530-69c7-4698-98b1-000000000002',
      version: 7, workflow_revision: 6, state: 'ESCALATED', language: 'hi',
      customer: 'Kiran Demo', vehicle: 'White compact SUV',
      description: 'Cabin blower cuts out intermittently.',
      booking: 'Cabin blower inspection', appointment_status: 'Completed',
      handoff_status: 'PENDING', escalation_reason: 'unresolved_post_service',
      escalation_summary: 'The cabin blower still cuts out after service. Follow-ups are paused.',
      history: [
        { title: 'Complaint received', detail: 'Customer reported intermittent blower operation.' },
        { title: 'Service completed', detail: 'Workshop inspected the cabin blower.' },
        { title: 'Issue persists', detail: 'Customer reported that the blower still cuts out.' },
        { title: 'Case escalated', detail: 'Advisor pickup requested.' },
      ],
    },
  ];
  const records = new Map(cases.map(item => [item.id, item]));

  function current(id) {
    const item = records.get(id);
    if (!item) throw requestError(404);
    return item;
  }

  function update(item, patch, event) {
    const next = { ...item, ...patch, version: item.version + 1, history: [...item.history, event] };
    records.set(next.id, next);
    return next;
  }

  return {
    cases,
    async get(id) {
      return current(id);
    },
    async pending() {
      return [...records.values()].filter(item => item.handoff_status === 'PENDING').map(item => ({
        case: item, language: item.language, reason: item.escalation_reason,
        summary: item.escalation_summary,
        appointment: { id: item.appointment_id, status: item.appointment_status },
      }));
    },
    async complete(item, summary) {
      const record = current(item.id);
      if (record.version !== item.version || record.state !== 'IN_SERVICE'
        || !record.appointment_id || record.appointment_id !== item.appointment_id) {
        throw requestError(409);
      }
      const detail = summary.trim();
      if (!detail) throw requestError(422);
      return update(record, {
        state: 'AWAITING_CONFIRMATION', workflow_revision: record.workflow_revision + 1,
      }, { title: 'Service completed', detail });
    },
    async acknowledge(item) {
      const record = current(item.id);
      if (record.version !== item.version || record.state !== 'ESCALATED'
        || record.handoff_status !== 'PENDING') {
        throw requestError(409);
      }
      return update(record, { handoff_status: 'ACKNOWLEDGED' }, {
        title: 'Escalation acknowledged', detail: 'The demo advisor took ownership. Follow-ups remain paused.',
      });
    },
  };
}
