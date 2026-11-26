"""End-to-end tests: every role's pages render, access control holds, and a full
patient journey (registration → OPD → pharmacy → lab → IPD → billing) works."""
from datetime import timedelta
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from billing.models import Invoice
from clinical.models import Admission, Bed, Prescription
from core.models import Notification
from laboratory.models import LabOrder, LabTest
from patients.models import Patient
from pharmacy.models import Medicine

PASSWORD = "Hospital@123"

PAGES = {
    "admin": ["core:dashboard", "patients:list", "appointments:list", "appointments:queue", "clinical:admission_list",
              "clinical:ward_list", "pharmacy:medicine_list", "pharmacy:prescription_list", "laboratory:order_list",
              "laboratory:test_list", "billing:invoice_list", "billing:reports", "accounts:user_list",
              "core:department_list", "core:audit_log", "core:notification_list", "accounts:user_create",
              "patients:create", "appointments:create", "clinical:admission_create"],
    "dr.sharma": ["core:dashboard", "patients:list", "appointments:list", "laboratory:order_list", "laboratory:order_create",
                  "clinical:admission_list", "appointments:queue"],
    "nurse.mary": ["core:dashboard", "patients:list", "appointments:list", "clinical:ward_list", "clinical:admission_list"],
    "reception": ["core:dashboard", "patients:list", "patients:create", "appointments:create", "billing:invoice_list"],
}

FORBIDDEN = {
    "reception": ["core:audit_log", "billing:reports", "accounts:user_list", "pharmacy:medicine_list"],
    "nurse.mary": ["accounts:user_list", "billing:invoice_list", "pharmacy:medicine_list"],
    "dr.sharma": ["accounts:user_list", "billing:reports", "core:audit_log"],
}


class HMSTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0, stdout=open("/dev/null", "w"))

    def login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password=PASSWORD))


class PageAccessTests(HMSTestCase):
    def test_every_role_can_open_its_pages(self):
        for username, names in PAGES.items():
            self.login(username)
            for name in names:
                with self.subTest(user=username, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_roles_are_blocked_from_other_modules(self):
        for username, names in FORBIDDEN.items():
            self.login(username)
            for name in names:
                with self.subTest(user=username, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        resp = self.client.get(reverse("patients:list"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), resp["Location"])

    def test_live_apis(self):
        self.login("admin")
        self.assertIn("stats", self.client.get(reverse("core:api_stats")).json())
        self.assertIn("unread", self.client.get(reverse("core:api_notifications")).json())
        self.assertIn("doctors", self.client.get(reverse("appointments:queue_api")).json())

    def test_login_lockout_after_repeated_failures(self):
        self.client.logout()
        for _ in range(5):
            self.client.post(reverse("accounts:login"), {"username": "reception", "password": "wrong"})
        resp = self.client.post(reverse("accounts:login"), {"username": "reception", "password": PASSWORD})
        self.assertContains(resp, "locked")

    def test_patient_signup(self):
        self.client.logout()
        resp = self.client.post(reverse("accounts:signup"), {
            "username": "newpatient", "first_name": "New", "last_name": "Person", "email": "n@example.com",
            "phone": "9000000000", "gender": "F", "date_of_birth": "1992-03-04",
            "password1": "S3cure-Passw0rd!", "password2": "S3cure-Passw0rd!",
        })
        self.assertRedirects(resp, reverse("core:dashboard"))
        self.assertTrue(Patient.objects.filter(user__username="newpatient").exists())


class PatientJourneyTest(HMSTestCase):
    def test_full_journey(self):
        doctor = User.objects.get(username="dr.sharma")
        tomorrow = timezone.localdate() + timedelta(days=1)

        # 1. Reception registers a patient and books an appointment
        self.login("reception")
        resp = self.client.post(reverse("patients:create"), {
            "first_name": "Test", "last_name": "Patient", "gender": "M", "phone": "9111111111",
            "date_of_birth": "1980-01-01",
        })
        patient = Patient.objects.get(phone="9111111111")
        self.assertRedirects(resp, reverse("patients:detail", args=[patient.pk]))
        self.assertTrue(patient.mrn.startswith("MRN"))

        slots = self.client.get(reverse("appointments:slots_api"), {"doctor": doctor.pk, "date": tomorrow.isoformat()}).json()["slots"]
        self.assertIn("09:00", slots)
        self.client.post(reverse("appointments:create"), {
            "patient": patient.pk, "doctor": doctor.pk, "date": tomorrow.isoformat(), "time": "09:00", "reason": "Fever",
        })
        appt = Appointment.objects.get(patient=patient)
        self.assertTrue(Notification.objects.filter(recipient=doctor, title="New appointment booked").exists())

        # double booking the same slot is rejected
        resp = self.client.post(reverse("appointments:create"), {
            "patient": patient.pk, "doctor": doctor.pk, "date": tomorrow.isoformat(), "time": "09:00"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Appointment.objects.filter(doctor=doctor, date=tomorrow, time="09:00").count(), 1)

        self.client.post(reverse("appointments:action", args=[appt.pk, "check_in"]))
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CHECKED_IN)

        # 2. Nurse records vitals
        self.login("nurse.mary")
        self.client.post(reverse("clinical:vitals_create", args=[patient.pk]) + f"?appointment={appt.pk}", {
            "temperature": "38.6", "pulse": "96", "bp_systolic": "120", "bp_diastolic": "80", "spo2": "97"})
        self.assertEqual(patient.vitals.count(), 1)

        # 3. Doctor consults, prescribes and orders a lab test
        self.login("dr.sharma")
        self.client.post(reverse("appointments:action", args=[appt.pk, "start"]))
        para = Medicine.objects.get(name="Paracetamol")
        cbc = LabTest.objects.get(code="CBC")
        stock_before = para.stock_quantity
        resp = self.client.post(reverse("clinical:consultation_create", args=[patient.pk]) + f"?appointment={appt.pk}", {
            "c-chief_complaint": "Fever for 3 days", "c-diagnosis": "Viral fever",
            "rx-TOTAL_FORMS": "1", "rx-INITIAL_FORMS": "0", "rx-MIN_NUM_FORMS": "0", "rx-MAX_NUM_FORMS": "1000",
            "rx-0-medicine": para.pk, "rx-0-dosage": "1 tablet", "rx-0-frequency": "1-1-1",
            "rx-0-duration_days": "3", "rx-0-quantity": "9", "rx-0-instructions": "after food",
            "lab-tests": [cbc.pk], "lab-priority": "urgent",
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context.get("form").errors)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.COMPLETED)
        rx = Prescription.objects.get(patient=patient)
        order = LabOrder.objects.get(patient=patient)

        # 4. Admin (pharmacy) dispenses (stock deducted)
        self.login("admin")
        self.client.post(reverse("pharmacy:prescription_dispense", args=[rx.pk]))
        rx.refresh_from_db()
        para.refresh_from_db()
        self.assertEqual(rx.status, Prescription.Status.DISPENSED)
        self.assertEqual(para.stock_quantity, stock_before - 9)

        # 5. Admin (lab) processes and publishes an abnormal result → doctor alerted
        self.login("admin")
        self.client.post(reverse("laboratory:order_action", args=[order.pk, "collect"]))
        self.client.post(reverse("laboratory:order_action", args=[order.pk, "process"]))
        self.client.post(reverse("laboratory:order_action", args=[order.pk, "result"]),
                         {"result_value": "WBC 14,000", "result_notes": "Leucocytosis", "is_abnormal": "on"})
        order.refresh_from_db()
        self.assertEqual(order.status, LabOrder.Status.COMPLETED)
        self.assertTrue(Notification.objects.filter(recipient=doctor, level="danger").exists())

        # 6. Doctor admits, then discharges (room charges billed)
        self.login("dr.sharma")
        bed = Bed.objects.filter(status=Bed.Status.AVAILABLE).first()
        self.client.post(reverse("clinical:admission_create"), {
            "patient": patient.pk, "bed": bed.pk, "attending_doctor": doctor.pk, "reason": "Observation"})
        admission = Admission.objects.get(patient=patient)
        bed.refresh_from_db()
        self.assertEqual(bed.status, Bed.Status.OCCUPIED)
        self.client.post(reverse("clinical:admission_discharge", args=[admission.pk]), {"discharge_summary": "Recovered."})
        bed.refresh_from_db()
        self.assertEqual(bed.status, Bed.Status.AVAILABLE)

        # 7. Admin (billing) settles the consolidated bill
        invoice = Invoice.objects.get(patient=patient)
        fee = doctor.doctor_profile.consultation_fee
        expected = fee + para.unit_price * 9 + cbc.price + bed.ward.daily_charge
        self.assertEqual(invoice.total, expected)
        self.login("admin")
        self.client.post(reverse("billing:invoice_action", args=[invoice.pk, "issue"]))
        self.client.post(reverse("billing:invoice_action", args=[invoice.pk, "pay"]),
                         {"pay-amount": str(invoice.total), "pay-method": "upi", "pay-reference": "UPI123"})
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.ISSUED)
        self.assertEqual(invoice.balance, Decimal("0.00"))
        self.assertEqual(invoice.payment_status, "paid")

        # Over-payment is rejected
        resp = self.client.post(reverse("billing:invoice_action", args=[invoice.pk, "pay"]), {"pay-amount": "10", "pay-method": "cash"})
        self.assertEqual(invoice.payments.count(), 1)

        # Detail pages render with real data
        for url in [reverse("patients:detail", args=[patient.pk]), reverse("billing:invoice_detail", args=[invoice.pk]),
                    reverse("billing:invoice_print", args=[invoice.pk]), reverse("billing:reports")]:
            self.login("admin")
            self.assertEqual(self.client.get(url).status_code, 200, url)


class ReceptionStatsTests(HMSTestCase):
    """The four live front-desk widgets: access rules and accurate, database-driven numbers."""

    url = "/api/reception/stats/"

    def stats(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def test_access_rules(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.login("dr.sharma")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.login("nurse.mary")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.login("reception")
        self.assertEqual(self.client.post(self.url).status_code, 405)
        data = self.stats()
        self.assertEqual(data["date"], timezone.localdate().isoformat())
        self.assertEqual(set(data["stats"]), {"waiting_patients", "completed_consultations",
                                              "cancelled_appointments", "todays_collection"})

    def test_numbers_follow_database_changes(self):
        from billing.services import add_charge
        from clinical.models import Consultation

        self.login("reception")
        today = timezone.localdate()
        doctor = User.objects.get(username="dr.sharma")
        patient = Patient.objects.first()
        before = self.stats()

        # cancel an appointment today (booked for a future date) -> cancelled +1
        appt = Appointment.objects.create(patient=patient, doctor=doctor, date=today + timedelta(days=3),
                                          time="15:15", token_number=99)
        self.client.post(reverse("appointments:action", args=[appt.pk, "cancel"]))
        # check in a scheduled patient -> waiting +1
        sched = Appointment.objects.create(patient=patient, doctor=doctor, date=today, time="19:45", token_number=98)
        self.client.post(reverse("appointments:action", args=[sched.pk, "check_in"]))
        # another checked-in patient finishes -> waiting -1, completed +1
        done = Appointment.objects.filter(date=today, status=Appointment.Status.CHECKED_IN).exclude(pk=sched.pk).first()
        done.status = Appointment.Status.COMPLETED
        done.save()
        # walk-in consultation without an appointment -> completed +1
        Consultation.objects.create(patient=patient, doctor=doctor, chief_complaint="Cough", diagnosis="URTI")
        # payment received at the desk -> collection +250.50
        invoice = add_charge(patient, "other", "Dressing", Decimal("500.00")).invoice
        self.client.post(reverse("billing:invoice_action", args=[invoice.pk, "pay"]),
                         {"pay-amount": "250.50", "pay-method": "cash"})

        after = self.stats()
        self.assertEqual(after["cancelled_appointments"], before["cancelled_appointments"] + 1)
        self.assertEqual(after["waiting_patients"], before["waiting_patients"])  # +1 checked in, -1 finished
        self.assertEqual(after["completed_consultations"], before["completed_consultations"] + 2)
        self.assertEqual(Decimal(after["todays_collection"]["amount"]),
                         Decimal(before["todays_collection"]["amount"]) + Decimal("250.50"))

    def test_dashboard_shows_widgets_only_for_reception(self):
        self.login("reception")
        html = self.client.get(reverse("core:dashboard")).content.decode()
        for label in ("Waiting patients", "Completed consultations", "Cancelled appointments", "Today&#x27;s collection"):
            self.assertIn(label, html)
        self.assertIn(self.url, html)
        self.login("dr.sharma")
        self.assertNotIn(self.url, self.client.get(reverse("core:dashboard")).content.decode())
