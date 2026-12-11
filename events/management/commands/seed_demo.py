"""python manage.py seed_demo  ->  demo organization, a published event and sample registrations."""
from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Organization
from events.models import Event, FormField, PageSection, Registration, TicketCategory
from events.services import bootstrap_event

User = get_user_model()

DEMO_EMAIL, DEMO_PASSWORD = "demo@example.com", "Demo@12345"
ADMIN_EMAIL, ADMIN_PASSWORD = "admin@example.com", "Admin@12345"


class Command(BaseCommand):
    help = "Create demo data (organization, event, registrations) and a platform admin."

    @transaction.atomic
    def handle(self, *args, **options):
        if not User.objects.filter(username=ADMIN_EMAIL).exists():
            User.objects.create_superuser(ADMIN_EMAIL, ADMIN_EMAIL, ADMIN_PASSWORD)

        user, created = User.objects.get_or_create(username=DEMO_EMAIL, defaults={"email": DEMO_EMAIL})
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save()
        org, _ = Organization.objects.get_or_create(
            user=user, defaults={"name": "Demo Tech Club", "phone": "9876543210", "description": "Demo organization."}
        )

        if Event.objects.filter(organization=org, name="TechFest 2027").exists():
            self.stdout.write("Demo data already exists.")
        else:
            event = Event.objects.create(
                organization=org, name="TechFest 2027", category="conference",
                description="A one-day festival of talks, workshops and demos for students and professionals.\n\nMeet builders, learn new tools and win prizes.",
                date=timezone.localdate() + timedelta(days=30), start_time=time(10, 0), end_time=time(17, 0),
                mode="offline", venue="Main Auditorium, Tech Park, Bengaluru", organizer_name="Demo Tech Club",
                contact_email=DEMO_EMAIL, contact_phone="9876543210", status="published", layout="modern",
                primary_color="#6f42c1", font="poppins", tagline="Learn. Build. Connect.",
                highlights="Free entry\n20+ speakers\nLive hackathon\nCertificates", max_registrations=100,
            )
            bootstrap_event(event)
            event.tickets.all().delete()
            general = TicketCategory.objects.create(event=event, name="General", quantity=50, description="Open to all")
            student = TicketCategory.objects.create(event=event, name="Student Pass", quantity=30, description="Valid student ID required")
            TicketCategory.objects.create(event=event, name="VIP", quantity=10, description="Front row + networking lunch")
            event.sections.filter(section_type__in=["speakers", "sponsors", "faqs"]).update(visible=True)
            FormField.objects.create(event=event, label="Year of study", field_type="dropdown", required=False,
                                     options="1st\n2nd\n3rd\n4th", order=2)
            FormField.objects.create(event=event, label="Interests", field_type="checkbox", required=False,
                                     options="AI\nWeb\nCloud\nSecurity", order=3)
            for i, (name, ticket) in enumerate([("Asha Rao", general), ("Ravi Kumar", student), ("Meera Nair", student)]):
                Registration.objects.create(
                    event=event, ticket=ticket, full_name=name, email=f"{name.split()[0].lower()}@example.com",
                    phone=f"98000000{i:02d}", answers={"Phone number": f"98000000{i:02d}", "College / Company": "Demo College",
                                                       "Year of study": "3rd", "Interests": "AI, Web"},
                )
            self.stdout.write(self.style.SUCCESS("Created demo event 'TechFest 2027'."))

        self.stdout.write(f"Organization login : {DEMO_EMAIL} / {DEMO_PASSWORD}")
        self.stdout.write(f"Platform admin     : {ADMIN_EMAIL} / {ADMIN_PASSWORD}  (at /admin/)")
