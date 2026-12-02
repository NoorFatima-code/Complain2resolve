import unittest

from fastapi.testclient import TestClient

from app import app


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_json_brief_excludes_complaint_and_applicant_text(self):
        response = self.client.post(
            "/api/export/brief",
            json={"category": "electricity"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        brief_text = str(body["brief"])
        self.assertIn("guidance_only", brief_text)
        self.assertNotIn("applicant", body["brief"])
        self.assertNotIn("complaint", body["brief"])

    def test_analysis_returns_verified_department_and_checklist(self):
        response = self.client.post(
            "/api/analyze",
            json={
                "complaint": (
                    "Mera bijli ka bill 5,000 se 28,000 aa gaya hai "
                    "aur meter reading ghalat lag rahi hai."
                )
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["analysis"]["category"], "electricity")
        self.assertEqual(body["analysis"]["issue_type"], "wrong_bill")
        self.assertEqual(len(body["department"]["required_documents"]), 4)
        self.assertTrue(body["department"]["official_portals"])

    def test_analysis_rejects_sensitive_identifiers_before_processing(self):
        response = self.client.post(
            "/api/analyze",
            json={"complaint": "Electricity issue, my CNIC is 35202-1234567-1"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("remove CNIC or mobile numbers", response.json()["detail"][0]["msg"])

    def test_application_generation_rejects_mobile_numbers(self):
        response = self.client.post(
            "/api/application",
            json={
                "complaint": "Call me at 03001234567 about my electricity bill.",
                "category": "electricity",
                "language": "English",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_application_generation_rejects_identifiers_in_applicant_fields(self):
        response = self.client.post(
            "/api/application",
            json={
                "complaint": "My electricity bill seems incorrect.",
                "category": "electricity",
                "applicant_address": "Lahore, 03001234567",
                "language": "English",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_pdf_endpoint_rejects_sensitive_identifiers(self):
        response = self.client.post(
            "/api/pdf",
            json={
                "application": "Please call me at 03001234567.",
                "language": "English",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_application_generation_uses_selected_language_and_department(self):
        response = self.client.post(
            "/api/application",
            json={
                "complaint": "My electricity bill seems incorrect.",
                "category": "electricity",
                "applicant_name": "Ayesha",
                "language": "English",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Ayesha", response.json()["application"])
        self.assertIn("Subject:", response.json()["application"])

    def test_pdf_endpoint_returns_downloadable_pdf(self):
        response = self.client.post(
            "/api/pdf",
            json={
                "application": "To,\nThe department\n\nSubject: Test application",
                "language": "English",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF-"))

    def test_demo_endpoint_returns_explicit_demo_timeline(self):
        response = self.client.post("/api/demo", json={"category": "electricity"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["reference"].startswith("DEMO-"))
        self.assertIn("not submitted", body["status"].lower())
        self.assertEqual(body["timeline"][-1]["event"], "Government submission")

    def test_analysis_includes_priority_guidance(self):
        response = self.client.post(
            "/api/analyze",
            json={"complaint": "Gas leak near the meter"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["priority"]["level"], "urgent")

    def test_readiness_endpoint_reports_document_progress(self):
        response = self.client.post(
            "/api/readiness",
            json={
                "category": "electricity",
                "checked_items": [0, 1],
                "complaint": "Wrong electricity bill",
                "issue_type": "wrong_bill",
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertGreater(body["readiness"]["percentage"], 0)
        self.assertEqual(body["priority"]["level"], "high")

    def test_route_export_returns_safe_text_summary(self):
        response = self.client.post(
            "/api/export/route",
            json={
                "complaint": "My electricity bill is incorrect",
                "category": "electricity",
                "issue_type": "wrong_bill",
            },
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("Documents to prepare:", body["summary"])
        self.assertIn("Official sources:", body["summary"])
        self.assertTrue(body["filename"].endswith("-route-summary.txt"))

    def test_route_export_rejects_sensitive_complaint(self):
        response = self.client.post(
            "/api/export/route",
            json={
                "complaint": "Call 03001234567 about my bill",
                "category": "electricity",
            },
        )
        self.assertEqual(response.status_code, 422)

    def test_feedback_records_only_category_and_helpfulness(self):
        response = self.client.post(
            "/api/feedback",
            json={"helpful": True, "category": "electricity"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["recorded"])
        self.assertTrue(body["in_memory"])
        self.assertGreater(body["total"], 0)

        summary = self.client.get("/api/feedback/electricity")
        self.assertEqual(summary.status_code, 200)
        self.assertGreater(summary.json()["helpful"], 0)


if __name__ == "__main__":
    unittest.main()
