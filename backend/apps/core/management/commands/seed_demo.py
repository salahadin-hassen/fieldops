"""Create a clearly-labelled demonstration organization.

All records are created through the domain services, so their history and audit trail are
genuine records of what this command did. Nothing here is real customer data.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.customers import services as customers
from apps.identity.models import Membership, Organization, Role, User
from apps.identity.services import create_organization
from apps.servicedesk import services as desk
from apps.servicedesk.models import ServiceCategory
from apps.workorders import services as wo

DEMO_SLUG_PREFIX = "demo-northwind"
DEMO_DOMAIN = "demo.fieldops.invalid"  # .invalid is reserved (RFC 2606): these addresses cannot receive mail

PEOPLE = [
    ("owner", "Olivia Owner", Role.OWNER),
    ("dispatch", "Dana Dispatcher", Role.MANAGER),
    ("tech.alex", "Alex Rivera", Role.TECHNICIAN),
    ("tech.sam", "Sam Okafor", Role.TECHNICIAN),
]

CUSTOMERS = [
    ("Harbor View Apartments", "Harbor View Property Mgmt", "Building A plant room", "200 Harbor Way", "Bayside"),
    ("Greenleaf Dental", "", "Clinic", "14 Elm Street", "Bayside"),
    ("Marisol Chen", "", "Home", "88 Cedar Lane", "Hillcrest"),
    ("Brightside Bakery", "Brightside Foods LLC", "Shop", "3 Market Square", "Old Town"),
]


class Command(BaseCommand):
    help = "Create the demo organization (labelled as demo data). Safe to run twice."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=None, help="Password for all demo users (default: generated).")
        parser.add_argument("--allow-production", action="store_true")

    def handle(self, *args, password=None, allow_production=False, **options):
        if settings.IS_PRODUCTION and not allow_production:
            raise CommandError("Refusing to seed demo data in production without --allow-production.")
        if Organization.objects.filter(slug__startswith=DEMO_SLUG_PREFIX).exists():
            self.stdout.write("Demo organization already exists; nothing to do.")
            return
        if password is None:
            import secrets

            password = secrets.token_urlsafe(12)

        users = {}
        for handle, name, _ in PEOPLE:
            email = f"{handle}@{DEMO_DOMAIN}"
            user = User.objects.filter(email=email).first() or User.objects.create_user(email, password, full_name=name)
            users[handle] = user

        owner = create_organization(users["owner"], name="Northwind Climate Services (Demo)")
        org = owner.organization
        org.slug = DEMO_SLUG_PREFIX
        org.default_tax_rate = Decimal("8.00")
        org.save()
        members = {"owner": owner}
        for handle, _, role in PEOPLE[1:]:
            members[handle] = Membership.objects.create(organization=org, user=users[handle], role=role)
        dispatch, alex, sam = members["dispatch"], members["tech.alex"], members["tech.sam"]
        repair = ServiceCategory.objects.get(organization=org, name="Repair")
        maintenance = ServiceCategory.objects.get(organization=org, name="Maintenance")

        sites = []
        for name, company, label, street, city in CUSTOMERS:
            c = customers.create_customer(
                dispatch,
                name=name,
                company_name=company,
                email="",
                phone="5550100000",
                notes="Demo record.",
                initial_location={"label": label, "address_line1": street, "city": city},
            )
            sites.append((c, c.locations.first()))

        def approved_job(idx, title, description, priority, category, lines):
            customer, location = sites[idx]
            sr = desk.create_service_request(
                dispatch,
                customer=customer,
                location=location,
                title=title,
                description=description,
                priority=priority,
                category=category,
            )
            est = desk.create_estimate(dispatch, sr)
            for kind, text, qty, price in lines:
                desk.add_line(
                    dispatch, est, kind=kind, description=text, quantity=Decimal(qty), unit_price=Decimal(price)
                )
            desk.submit_estimate(dispatch, est)
            desk.decide_estimate(dispatch, est, approve=True, decided_by_name=customer.name, method="phone")
            return sr, est

        today = timezone.now().replace(minute=0, second=0, microsecond=0)
        tomorrow9 = (today + timedelta(days=1)).replace(hour=9)

        # 1. Open request, not yet estimated.
        desk.create_service_request(
            dispatch,
            customer=sites[2][0],
            location=sites[2][1],
            title="Thermostat unresponsive",
            description="Display blank since power cut.",
            priority="normal",
            category=repair,
        )
        # 2. Estimate awaiting customer approval.
        sr = desk.create_service_request(
            dispatch,
            customer=sites[3][0],
            location=sites[3][1],
            title="Walk-in cooler annual service",
            description="Annual maintenance due.",
            priority="normal",
            category=maintenance,
        )
        est = desk.create_estimate(dispatch, sr)
        desk.add_line(
            dispatch, est, kind="labor", description="Cooler service", quantity=Decimal("3"), unit_price=Decimal("95")
        )
        desk.submit_estimate(dispatch, est)
        # 3. Work order in progress (Alex, today).
        _, est = approved_job(
            0,
            "Rooftop unit short-cycling",
            "RTU-2 trips every few minutes.",
            "high",
            repair,
            [("labor", "Diagnose and repair", "2", "95"), ("material", "Contactor 40A", "1", "38.50")],
        )
        job = desk.convert_to_work_order(dispatch, est)
        wo.schedule(dispatch, job, start=today - timedelta(hours=1), end=today + timedelta(hours=2))
        wo.assign(dispatch, job, technician=alex)
        wo.perform(alex, job, "start")
        # 4. Assigned for tomorrow (Sam).
        _, est = approved_job(
            1,
            "Compressor noise",
            "Loud rattle from outdoor unit.",
            "normal",
            repair,
            [("labor", "Inspect compressor mounts", "1.5", "95")],
        )
        job = desk.convert_to_work_order(dispatch, est)
        wo.schedule(dispatch, job, start=tomorrow9, end=tomorrow9 + timedelta(hours=2))
        wo.assign(dispatch, job, technician=sam)
        # 5. Approved estimate ready to convert.
        approved_job(
            2, "Duct cleaning", "Whole-home duct cleaning.", "low", maintenance, [("labor", "Duct cleaning", "4", "80")]
        )

        self.stdout.write(self.style.SUCCESS(f"Demo organization created: /o/{org.slug}"))
        self.stdout.write("Demo sign-ins (all share one password):")
        for handle, name, role in PEOPLE:
            self.stdout.write(f"  {role:<10} {handle}@{DEMO_DOMAIN}  ({name})")
        self.stdout.write(f"  password: {password}")
