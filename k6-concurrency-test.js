// TC-03: 50 nguoi dung cung dat mot phong, mot khung gio. Mong doi 1 x 201 va 49 x 409.
// Chay: k6 run k6-concurrency-test.js        (cong khac: k6 run -e BASE_URL=http://localhost:9080 ...)
import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE = __ENV.BASE_URL || 'http://localhost:8080';
const JSON_TYPE = { 'Content-Type': 'application/json' };
const created = new Counter('booking_created');
const conflict = new Counter('booking_conflict');

export const options = {
  scenarios: { race: { executor: 'per-vu-iterations', vus: 50, iterations: 1 } },
  thresholds: { booking_created: ['count==1'], booking_conflict: ['count==49'] },
};

export function setup() {
  const res = http.post(`${BASE}/api/v1/auth/login`, JSON.stringify({ email: 'member@wsh.vn', password: 'Demo@123' }), { headers: JSON_TYPE });
  // Moi lan chay chon mot ngay ngau nhien trong 1 nam toi de khong dung khung gio cu
  const day = new Date(Date.now() + (7 + Math.floor(Math.random() * 358)) * 86400000).toISOString().slice(0, 10);
  return { token: res.json('accessToken'), day };
}

export default function ({ token, day }) {
  const res = http.post(`${BASE}/api/v1/bookings`, JSON.stringify({
    spaceId: '20000000-0000-0000-0000-000000000001',
    startTime: `${day}T09:00:00+07:00`,
    endTime: `${day}T11:00:00+07:00`,
    paymentProvider: 'VNPAY',
  }), { headers: { ...JSON_TYPE, Authorization: `Bearer ${token}` } });
  if (res.status === 201) created.add(1);
  if (res.status === 409) conflict.add(1);
  check(res, { '201 hoặc 409': (r) => r.status === 201 || r.status === 409 });
}
