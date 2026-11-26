"""Load demo data: departments, admin/doctor/nurse/receptionist logins, patients, medicines, lab tests, wards and appointments.

    python manage.py seed_demo

Safe to run more than once (existing records are left alone).
"""
from datetime import date, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import DoctorProfile, User
from appointments.models import Appointment
from appointments.services import book_appointment
from clinical.models import Bed, Ward
from core import roles
from core.models import Department
from laboratory.models import LabTest
from patients.models import Patient
from pharmacy.models import Medicine, StockTransaction

DEMO_PASSWORD = "Hospital@123"

DEPARTMENTS = ["General Medicine", "Cardiology", "Pediatrics", "Orthopedics", "Gynecology", "Emergency"]

STAFF = [
    ("admin", "Asha", "Menon", roles.ADMIN),
    ("dr.sharma", "Rahul", "Sharma", roles.DOCTOR),
    ("dr.iyer", "Priya", "Iyer", roles.DOCTOR),
    ("dr.khan", "Imran", "Khan", roles.DOCTOR),
    ("nurse.mary", "Mary", "Joseph", roles.NURSE),
    ("reception", "Karan", "Patel", roles.RECEPTIONIST),
]

DOCTORS = {
    "dr.sharma": ("General Medicine", "General Physician", "MBBS, MD", 500),
    "dr.iyer": ("Cardiology", "Cardiologist", "MBBS, DM Cardiology", 900),
    "dr.khan": ("Pediatrics", "Pediatrician", "MBBS, DCH", 600),
}

PATIENTS = [
    ("Anil", "Kumar", "M", date(1978, 4, 12), "B+", "9876500001"),
    ("Fatima", "Sheikh", "F", date(1990, 9, 3), "O+", "9876500002"),
    ("Rohan", "Verma", "M", date(2015, 1, 21), "A+", "9876500003"),
    ("Lakshmi", "Nair", "F", date(1955, 6, 30), "AB+", "9876500004"),
    ("George", "Thomas", "M", date(1984, 11, 17), "O-", "9876500005"),
    ("Meera", "Reddy", "F", date(1999, 2, 8), "B-", "9876500006"),
]

MEDICINES = [
    ("Paracetamol", "Acetaminophen", "Analgesic", "tablet", "500 mg", "2.00", 800),
    ("Amoxicillin", "Amoxicillin", "Antibiotic", "capsule", "500 mg", "8.50", 400),
    ("Azithromycin", "Azithromycin", "Antibiotic", "tablet", "500 mg", "22.00", 120),
    ("Metformin", "Metformin HCl", "Antidiabetic", "tablet", "500 mg", "3.00", 600),
    ("Amlodipine", "Amlodipine", "Antihypertensive", "tablet", "5 mg", "4.00", 350),
    ("Atorvastatin", "Atorvastatin", "Statin", "tablet", "10 mg", "6.00", 30),
    ("Pantoprazole", "Pantoprazole", "Antacid", "tablet", "40 mg", "5.50", 500),
    ("Cetirizine", "Cetirizine", "Antihistamine", "tablet", "10 mg", "1.50", 45),
    ("Cough Syrup", "Dextromethorphan", "Antitussive", "syrup", "100 ml", "85.00", 60),
    ("Ceftriaxone", "Ceftriaxone", "Antibiotic", "injection", "1 g", "65.00", 80),
    ("ORS", "Oral rehydration salts", "Electrolyte", "other", "21 g", "20.00", 200),
    ("Salbutamol Inhaler", "Salbutamol", "Bronchodilator", "inhaler", "100 mcg", "180.00", 25),
]

LAB_TESTS = [
    ("CBC", "Complete Blood Count", "Haematology", "Blood", "350", "See report", ""),
    ("FBS", "Fasting Blood Sugar", "Biochemistry", "Blood", "120", "70–100", "mg/dL"),
    ("HBA1C", "HbA1c", "Biochemistry", "Blood", "550", "4.0–5.6", "%"),
    ("LFT", "Liver Function Test", "Biochemistry", "Blood", "750", "See report", ""),
    ("KFT", "Kidney Function Test", "Biochemistry", "Blood", "700", "See report", ""),
    ("LIPID", "Lipid Profile", "Biochemistry", "Blood", "650", "Total chol < 200", "mg/dL"),
    ("TSH", "Thyroid Stimulating Hormone", "Endocrinology", "Blood", "400", "0.4–4.0", "mIU/L"),
    ("URINE", "Urine Routine", "Clinical Pathology", "Urine", "200", "See report", ""),
    ("ECG", "Electrocardiogram", "Cardiology", "—", "300", "Normal sinus rhythm", ""),
    ("XRAY-CH", "Chest X-Ray", "Radiology", "—", "600", "", ""),
]

WARDS = [
    ("General Ward A", "general", "1", "1200", 10),
    ("Private Rooms", "private", "2", "4500", 6),
    ("ICU", "icu", "3", "12000", 4),
    ("Pediatric Ward", "pediatric", "1", "1500", 6),
]


class Command(BaseCommand):
    help = "Seed the database with demo data for every module."

    @transaction.atomic
    def handle(self, *args, **options):
        depts = {name: Department.objects.get_or_create(name=name)[0] for name in DEPARTMENTS}

        users = {}
        for username, first, last, role in STAFF:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last, "role": role,
                          "email": f"{username.replace('.', '')}@hospital.example"},
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                if role == roles.ADMIN:
                    user.is_staff = user.is_superuser = True
                user.save()
            users[username] = user

        for username, (dept, spec, qual, fee) in DOCTORS.items():
            DoctorProfile.objects.get_or_create(user=users[username], defaults={
                "department": depts[dept], "specialization": spec, "qualification": qual,
                "consultation_fee": Decimal(fee), "available_from": time(9, 0), "available_to": time(20, 0),
            })

        patients = []
        for i, (first, last, gender, dob, blood, phone) in enumerate(PATIENTS):
            p, _ = Patient.objects.get_or_create(phone=phone, defaults={
                "first_name": first, "last_name": last, "gender": gender, "date_of_birth": dob,
                "blood_group": blood, "city": "Bengaluru", "registered_by": users["reception"],
                "allergies": "Penicillin" if i == 1 else "",
                "chronic_conditions": "Type 2 diabetes, hypertension" if i == 3 else "",
            })
            patients.append(p)

        for name, generic, cat, form, strength, price, stock in MEDICINES:
            med, created = Medicine.objects.get_or_create(name=name, strength=strength, form=form, defaults={
                "generic_name": generic, "category": cat, "unit_price": Decimal(price), "stock_quantity": stock,
                "reorder_level": 50, "batch_number": "B2026-01",
                "expiry_date": timezone.localdate() + timedelta(days=40 if name == "Cetirizine" else 400),
            })
            if created:
                StockTransaction.objects.create(medicine=med, type="purchase", quantity=stock, reference="Opening stock")

        for code, name, cat, sample, price, rng, unit in LAB_TESTS:
            LabTest.objects.get_or_create(code=code, defaults={
                "name": name, "category": cat, "sample_type": sample, "price": Decimal(price),
                "normal_range": rng, "unit": unit})

        for name, wtype, floor, charge, beds in WARDS:
            ward, created = Ward.objects.get_or_create(name=name, defaults={
                "ward_type": wtype, "floor": floor, "daily_charge": Decimal(charge)})
            if created:
                prefix = "".join(w[0] for w in name.split()).upper()[:3]
                Bed.objects.bulk_create([Bed(ward=ward, number=f"{prefix}-{n:02d}") for n in range(1, beds + 1)])

        # A few appointments for tomorrow so the queue and dashboards have data
        if not Appointment.objects.exists():
            day = timezone.localdate() + timedelta(days=1)
            doctors = [users["dr.sharma"], users["dr.iyer"], users["dr.khan"]]
            for i, patient in enumerate(patients):
                book_appointment(patient=patient, doctor=doctors[i % 3], date=day,
                                 time=time(10 + i // 3, (i % 3) * 15), reason="Follow-up visit",
                                 booked_by=users["reception"])

        self._seed_week_activity(users, patients)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"All demo accounts use the password: {DEMO_PASSWORD}")
        for username, _, _, role in STAFF:
            self.stdout.write(f"  {username:<12} {role}")

    def _seed_week_activity(self, users, patients):
        """Fill the week around today so dashboards and charts have something to show."""
        from clinical.models import Admission

        today = timezone.localdate()
        if Appointment.objects.filter(date=today).exists():
            return
        doctors = [users["dr.sharma"], users["dr.iyer"], users["dr.khan"]]
        S = Appointment.Status
        now = timezone.now()
        # past 6 days: completed visits; upcoming 6 days: scheduled bookings
        for offset in list(range(-6, 0)) + list(range(1, 7)):
            day = today + timedelta(days=offset)
            if Appointment.objects.filter(date=day).exists():
                continue
            for i in range(2 + (offset * 7) % 5):
                appt = book_appointment(patient=patients[(i + offset) % len(patients)], doctor=doctors[i % 3], date=day,
                                        time=time(9 + i, 30 if offset % 2 else 0), reason="Consultation",
                                        booked_by=users["reception"])
                if offset < 0:
                    appt.status = S.NO_SHOW if i == 3 else S.COMPLETED
                    appt.save(update_fields=["status"])
        # today: a realistic mix of states
        plan = [S.COMPLETED, S.COMPLETED, S.COMPLETED, S.IN_CONSULTATION, S.CHECKED_IN, S.CHECKED_IN,
                S.CHECKED_IN, S.SCHEDULED, S.SCHEDULED, S.SCHEDULED]
        for i, status in enumerate(plan):
            appt = book_appointment(patient=patients[i % len(patients)], doctor=doctors[i % 3], date=today,
                                    time=time(9 + i // 3, (i % 3) * 20), reason="OPD visit", booked_by=users["reception"])
            appt.status = status
            if status in (S.CHECKED_IN, S.IN_CONSULTATION, S.COMPLETED):
                appt.checked_in_at = now - timedelta(minutes=10 + 7 * (len(plan) - i))
            appt.save(update_fields=["status", "checked_in_at"])
        # a few inpatients
        if not Admission.objects.filter(status=Admission.Status.ADMITTED).exists():
            free = list(Bed.objects.filter(status=Bed.Status.AVAILABLE).select_related("ward"))
            for patient, bed, doctor in zip(patients[3:6], [free[0], free[11], free[16]], doctors):
                Admission.objects.create(patient=patient, bed=bed, attending_doctor=doctor, reason="Observation",
                                         admitted_by=users["reception"], admitted_at=now - timedelta(days=2))
                bed.status = Bed.Status.OCCUPIED
                bed.save(update_fields=["status"])
