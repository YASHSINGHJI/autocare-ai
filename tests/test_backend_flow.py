"""Run on a freshly seeded disposable backend. Set AUTOCARE_QA_FIXTURE to a
local JSON file with port, date, and customers (two objects with vehicle_id
and headers for distinct test principals). Both vehicles must have no open
case and the date must have an available slot. Keep credentials out of Git.
"""
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener
from uuid import uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


@unittest.skipUnless(os.getenv("AUTOCARE_QA_FIXTURE"), "needs disposable local backend fixture")
class ComplaintBookingTests(unittest.TestCase):
    def test_owned_complaints_compete_for_one_slot(self):
        fixture = json.loads(Path(os.environ["AUTOCARE_QA_FIXTURE"]).read_text(encoding="utf-8-sig"))
        first, second = fixture["customers"]
        self.assertNotEqual(first["vehicle_id"], second["vehicle_id"])
        self.assertNotEqual(first["headers"], second["headers"])

        def call(customer, path, body=None, key=None):
            headers = dict(customer["headers"])
            if body is not None:
                headers.update({"Content-Type": "application/json", "Idempotency-Key": key or str(uuid4())})
            request = Request(f"http://127.0.0.1:{int(fixture['port'])}/v1/{path}",
                              data=None if body is None else json.dumps(body).encode(), headers=headers)
            try:
                response = build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10)
            except HTTPError as error:
                response = error
            with response:
                return response.status, json.load(response)

        cases = []
        for customer in (first, second):
            payload = {"vehicle_id": customer["vehicle_id"], "description": "Cabin fan rattles", "language": "en"}
            key = str(uuid4())
            status, case = call(customer, "complaints", payload, key)
            self.assertEqual(status, 201)
            self.assertEqual(case["state"], "RECEIVED")
            self.assertEqual(call(customer, "complaints", payload, key), (201, case))
            path = f"complaints/{case['id']}"
            status, classified = call(customer, path + "/classify", {
                "expected_version": case["version"], "category": "mechanical",
                "safety_flag": False, "assessment": "clear"})
            self.assertEqual(status, 200)
            self.assertEqual(classified["state"], "CLASSIFIED")
            cases.append((customer, path, classified))

        self.assertEqual(call(second, cases[0][1])[0], 404)
        slot_sets = []
        for customer, _, case in cases:
            status, slots = call(customer, f"slots?complaint_id={case['id']}&date={fixture['date']}")
            self.assertEqual(status, 200)
            slot_sets.append({s["id"] for s in slots})
        common = slot_sets[0] & slot_sets[1]
        self.assertTrue(common, "fixture needs a shared available slot")
        slot_id = sorted(common)[0]
        barrier = Barrier(2, timeout=10)

        def book(item):
            customer, path, case = item
            payload = {"expected_version": case["version"], "slot_id": slot_id}
            key = str(uuid4())
            barrier.wait()
            status, result = call(customer, path + "/book", payload, key)
            return status, result, payload, key

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(book, cases))
        self.assertCountEqual([row[0] for row in outcomes], [200, 409])
        for (customer, path, case), (status, result, payload, key) in zip(cases, outcomes):
            read_status, saved = call(customer, path)
            self.assertEqual(read_status, 200)
            if status == 200:
                self.assertEqual(call(customer, path + "/book", payload, key), (200, result))
                self.assertTrue(result["appointment_id"])
                self.assertEqual(saved["appointment_id"], result["appointment_id"])
                self.assertEqual(saved["state"], "BOOKED")
            else:
                self.assertEqual(result["code"], "slot_taken")
                self.assertEqual(saved["version"], case["version"])
                self.assertEqual(saved["state"], "CLASSIFIED")
                self.assertIsNone(saved["appointment_id"])
