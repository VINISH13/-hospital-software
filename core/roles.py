"""Central definition of user roles. Import from here instead of hard-coding strings."""

ADMIN = "admin"
DOCTOR = "doctor"
NURSE = "nurse"
RECEPTIONIST = "receptionist"
PHARMACIST = "pharmacist"
LAB_TECH = "lab_tech"
ACCOUNTANT = "accountant"
PATIENT = "patient"

CHOICES = [
    (ADMIN, "Administrator"),
    (DOCTOR, "Doctor"),
    (NURSE, "Nurse"),
    (RECEPTIONIST, "Receptionist"),
    (PHARMACIST, "Pharmacist"),
    (LAB_TECH, "Lab Technician"),
    (ACCOUNTANT, "Accountant"),
    (PATIENT, "Patient"),
]

STAFF = (ADMIN, DOCTOR, NURSE, RECEPTIONIST, PHARMACIST, LAB_TECH, ACCOUNTANT)
CLINICAL = (DOCTOR, NURSE)
