"""Business logic kept out of the views: event bootstrap, safe registration, email."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.urls import reverse

from .models import Event, FormField, PageSection, Registration, TicketCategory

logger = logging.getLogger(__name__)


class RegistrationError(Exception):
    """Raised with a user-friendly message when a registration cannot be completed."""


SAMPLE_CONTENT = {
    "schedule": "10:00 AM | Registration & welcome\n11:00 AM | Opening keynote\n01:00 PM | Lunch break\n02:00 PM | Workshops",
    "speakers": "Jane Doe | Keynote speaker | Short bio goes here",
    "sponsors": "Acme Corp | https://example.com",
    "faqs": "Is registration free? | Yes, all registrations are free.\nWill I get a confirmation? | Yes, by email.",
}
DEFAULT_SECTIONS = [  # (type, title, visible)
    ("about", "About the Event", True),
    ("schedule", "Event Schedule", True),
    ("speakers", "Speakers & Guests", False),
    ("sponsors", "Sponsors", False),
    ("venue", "Venue Details", True),
    ("faqs", "FAQs", False),
    ("contact", "Contact Us", True),
]


def bootstrap_event(event):
    """Give a new event sensible defaults so the org can publish quickly."""
    for index, (section_type, title, visible) in enumerate(DEFAULT_SECTIONS):
        content = event.description if section_type == "about" else SAMPLE_CONTENT.get(section_type, "")
        PageSection.objects.create(
            event=event, section_type=section_type, title=title, content=content, order=index, visible=visible
        )
    TicketCategory.objects.create(event=event, name="General", quantity=event.max_registrations or 100)
    FormField.objects.create(event=event, label="Phone number", field_type="phone", required=True, order=0)
    FormField.objects.create(event=event, label="College / Company", field_type="text", required=False, order=1)


def create_registration(event, form):
    """Create a registration safely.

    The event row is locked (SELECT ... FOR UPDATE on PostgreSQL/MySQL) so two people
    clicking at the same moment cannot take the last seat twice.
    """
    data = form.cleaned_data
    email = data["email"].lower()
    try:
        with transaction.atomic():
            locked = Event.objects.select_for_update().get(pk=event.pk)
            is_open, reason = locked.registration_status()
            if not is_open:
                raise RegistrationError(reason)
            ticket = data["ticket"]
            if ticket.event_id != locked.pk:
                raise RegistrationError("Invalid ticket category.")
            if ticket.registrations.count() >= ticket.quantity:
                raise RegistrationError(f'"{ticket.name}" tickets are sold out.')
            if Registration.objects.filter(event=locked, email__iexact=email).exists():
                raise RegistrationError("This email is already registered for this event.")
            return Registration.objects.create(
                event=locked,
                ticket=ticket,
                full_name=data["full_name"],
                email=email,
                phone=form.phone,
                answers=form.get_answers(),
            )
    except IntegrityError:
        raise RegistrationError("This email is already registered for this event.")


def send_confirmation_email(request, registration):
    event = registration.event
    link = request.build_absolute_uri(
        reverse("events:confirmation", kwargs={"slug": event.slug, "reg_id": registration.registration_id})
    )
    body = render_to_string("emails/confirmation.txt", {"registration": registration, "event": event, "link": link})
    try:
        send_mail(f"Registration confirmed: {event.name}", body, settings.DEFAULT_FROM_EMAIL, [registration.email])
    except Exception:  # never lose a registration because the mail server is down
        logger.exception("Could not send confirmation email for %s", registration.registration_id)
