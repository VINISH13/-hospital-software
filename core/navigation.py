"""Sidebar navigation registry.

To plug in a new module, add a section/entry here. Each entry is
(label, bootstrap-icon, url name, allowed roles). ``None`` = every signed-in user.
Entries restricted to the patient role are only shown to actual patients.
"""
from django.urls import NoReverseMatch, reverse

from . import roles as R

NAVIGATION = [
    ("Overview", [
        ("Dashboard", "bi-grid-1x2", "core:dashboard", None),
    ]),
    ("Patient Care", [
        ("Patients", "bi-people", "patients:list", (R.DOCTOR, R.NURSE, R.RECEPTIONIST, R.ACCOUNTANT)),
        ("Appointments", "bi-calendar2-check", "appointments:list", (R.DOCTOR, R.NURSE, R.RECEPTIONIST)),
        ("OPD Live Queue", "bi-display", "appointments:queue", (R.DOCTOR, R.NURSE, R.RECEPTIONIST)),
        ("Admissions (IPD)", "bi-hospital", "clinical:admission_list", (R.DOCTOR, R.NURSE, R.RECEPTIONIST)),
        ("Wards & Beds", "bi-door-open", "clinical:ward_list", (R.DOCTOR, R.NURSE, R.RECEPTIONIST)),
    ]),
    ("Pharmacy", [
        ("Prescriptions", "bi-capsule", "pharmacy:prescription_list", (R.PHARMACIST,)),
        ("Medicines & Stock", "bi-box-seam", "pharmacy:medicine_list", (R.PHARMACIST,)),
    ]),
    ("Laboratory", [
        ("Lab Orders", "bi-eyedropper", "laboratory:order_list", (R.LAB_TECH, R.DOCTOR)),
        ("Test Catalog", "bi-list-check", "laboratory:test_list", (R.LAB_TECH,)),
    ]),
    ("Finance", [
        ("Invoices", "bi-receipt", "billing:invoice_list", (R.ACCOUNTANT, R.RECEPTIONIST)),
        ("Financial Reports", "bi-graph-up-arrow", "billing:reports", (R.ACCOUNTANT,)),
    ]),
    ("My Health", [
        ("My Appointments", "bi-calendar-heart", "appointments:my", (R.PATIENT,)),
        ("Book Appointment", "bi-plus-circle", "appointments:book", (R.PATIENT,)),
        ("My Medical Records", "bi-file-earmark-medical", "patients:my_records", (R.PATIENT,)),
        ("My Bills", "bi-wallet2", "billing:my_invoices", (R.PATIENT,)),
    ]),
    ("Administration", [
        ("Staff & Users", "bi-person-badge", "accounts:user_list", (R.ADMIN,)),
        ("Departments", "bi-diagram-3", "core:department_list", (R.ADMIN,)),
        ("Audit Log", "bi-shield-check", "core:audit_log", (R.ADMIN,)),
    ]),
]


SECTION_ICONS = {
    "Overview": "bi-grid-1x2",
    "Patient Care": "bi-heart-pulse",
    "Pharmacy": "bi-capsule",
    "Laboratory": "bi-eyedropper",
    "Finance": "bi-cash-coin",
    "My Health": "bi-person-heart",
    "Administration": "bi-gear",
}


def _allowed(user, allowed_roles):
    if allowed_roles is None:
        return True
    if allowed_roles == (R.PATIENT,):
        return user.role == R.PATIENT and not user.is_superuser
    return user.has_role(*allowed_roles)


def build_navigation(user, current_path=""):
    sections = []
    for title, entries in NAVIGATION:
        items = []
        for label, icon, url_name, allowed in entries:
            if not _allowed(user, allowed):
                continue
            try:
                url = reverse(url_name)
            except NoReverseMatch:
                continue
            active = current_path == url if url == "/" else current_path.startswith(url)
            items.append({"label": label, "icon": icon, "url": url, "active": active})
        if items:
            sections.append({
                "title": title, "items": items, "icon": SECTION_ICONS.get(title, "bi-folder"),
                "active": any(i["active"] for i in items),
            })
    return sections
