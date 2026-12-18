import assert from 'node:assert/strict';
import test from 'node:test';
import { createApiGateway, createFixtureGateway, appointmentStatus } from './service.mjs';

test('completes the current appointment and moves the complaint to confirmation', async () => {
  const gateway = createFixtureGateway();
  const active = gateway.cases.find(item => item.state === 'IN_SERVICE');
  await assert.rejects(gateway.complete(active, '  '), { status: 422 });
  const completed = await gateway.complete(active, 'Replaced the compressor relay.');
  assert.equal(completed.state, 'AWAITING_CONFIRMATION');
  assert.equal(appointmentStatus(completed), 'Completed');
  assert.equal(completed.version, active.version + 1);
  assert.equal(completed.history.at(-1).detail, 'Replaced the compressor relay.');
  assert.equal((await gateway.get(active.id)).state, 'AWAITING_CONFIRMATION');
  await assert.rejects(gateway.complete(active, 'Repeat'), { status: 409 });
});

test('acknowledges a pending escalation without closing it', async () => {
  const gateway = createFixtureGateway();
  const [handoff] = await gateway.pending();
  const acknowledged = await gateway.acknowledge(handoff.case);
  assert.equal(acknowledged.state, 'ESCALATED');
  assert.equal(acknowledged.handoff_status, 'ACKNOWLEDGED');
  assert.equal((await gateway.pending()).length, 0);
  await assert.rejects(gateway.acknowledge(acknowledged), { status: 409 });
});

test('uses the approved live method, paths, version and idempotency header', async () => {
  const fixture = createFixtureGateway();
  const active = fixture.cases.find(item => item.state === 'IN_SERVICE');
  const [handoff] = await fixture.pending();
  const calls = [];
  const gateway = createApiGateway(async (url, options) => {
    calls.push({ url, options });
    return Response.json(calls.length === 2 ? [handoff] : active);
  });
  await gateway.get(active.id);
  await gateway.pending();
  await gateway.complete(active, 'Inspected and repaired.');
  await gateway.acknowledge(handoff.case);
  assert.deepEqual(calls.map(call => [call.options.method, call.url]), [
    ['GET', '/v1/complaints/' + active.id],
    ['GET', '/v1/handoffs?status=PENDING'],
    ['POST', '/v1/complaints/' + active.id + '/complete-service'],
    ['POST', '/v1/complaints/' + handoff.case.id + '/acknowledge'],
  ]);
  assert.equal(calls[2].options.credentials, 'same-origin');
  const key = calls[2].options.headers.get('Idempotency-Key');
  assert.ok(key);
  assert.notEqual(key, calls[3].options.headers.get('Idempotency-Key'));
  assert.deepEqual(JSON.parse(calls[2].options.body), {
    appointment_id: active.appointment_id,
    summary: 'Inspected and repaired.',
    expected_version: active.version,
  });
  assert.deepEqual(JSON.parse(calls[3].options.body), {
    expected_version: handoff.case.version,
  });
});

test('never swaps in fixtures when live staff access is denied', async () => {
  const gateway = createApiGateway(async () => Response.json({ code: 'forbidden' }, { status: 403 }));
  await assert.rejects(gateway.pending(), { status: 403, resource: 'queue' });
});

test('renders unknown live appointment status without guessing an escalated booking', () => {
  assert.equal(appointmentStatus({ state: 'ESCALATED', appointment_id: 'id' }), 'Status unavailable');
  assert.equal(appointmentStatus({ state: 'BOOKED', appointment_id: 'id' }), 'Booked');
  assert.equal(appointmentStatus({ state: 'RECEIVED', appointment_id: null }), 'No appointment');
});

test('targets the loopback staff API with a bearer credential and no cookies', async () => {
  const calls = [];
  const gateway = createApiGateway(async (url, options) => {
    calls.push({ url, options });
    return Response.json([]);
  }, { staffToken: 'synthetic-unit-test-token' });
  await gateway.pending();
  assert.equal(calls[0].url, 'http://127.0.0.1:8000/v1/handoffs?status=PENDING');
  assert.equal(calls[0].options.headers.get('Authorization'), 'Bearer synthetic-unit-test-token');
  assert.equal(calls[0].options.credentials, 'omit');
  assert.equal(calls[0].options.redirect, 'error');
});
