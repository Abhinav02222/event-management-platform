from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Organization

from .models import Event, FormField, Registration, TicketCategory
from .services import bootstrap_event

User = get_user_model()
PASSWORD = "Str0ng-Pass!42"


def make_org(email, name):
    user = User.objects.create_user(username=email, email=email, password=PASSWORD)
    return Organization.objects.create(user=user, name=name, phone="9876543210")


def make_event(org, name="Fest", status="published", **extra):
    event = Event.objects.create(
        organization=org, name=name, description="Desc", date=timezone.localdate() + timedelta(days=10),
        start_time=time(10, 0), end_time=time(12, 0), venue="Hall", organizer_name="Org",
        contact_email="o@example.com", status=status, **extra,
    )
    bootstrap_event(event)
    return event


class AccessControlTests(TestCase):
    def setUp(self):
        self.org_a, self.org_b = make_org("a@example.com", "A"), make_org("b@example.com", "B")
        self.event_b = make_event(self.org_b, "B's event")
        Registration.objects.create(event=self.event_b, ticket=self.event_b.tickets.first(),
                                    full_name="Secret Person", email="s@example.com")

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("events:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_org_cannot_touch_another_orgs_event(self):
        self.client.login(username="a@example.com", password=PASSWORD)
        pk = self.event_b.pk
        for name in ("manage", "edit", "delete", "tickets", "form_builder", "page_builder", "participants", "preview"):
            self.assertEqual(self.client.get(reverse(f"events:{name}", args=[pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("events:status", args=[pk, "cancel"])).status_code, 404)
        self.event_b.refresh_from_db()
        self.assertEqual(self.event_b.status, "published")

    def test_participant_export_is_scoped(self):
        self.client.login(username="b@example.com", password=PASSWORD)
        response = self.client.get(reverse("events:participants", args=[self.event_b.pk]) + "?export=csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Secret Person", response.content.decode())
        self.client.login(username="a@example.com", password=PASSWORD)
        self.assertEqual(
            self.client.get(reverse("events:participants", args=[self.event_b.pk]) + "?export=csv").status_code, 404
        )


class SignupTests(TestCase):
    def test_signup_creates_org_and_logs_in(self):
        response = self.client.post(reverse("accounts:signup"), {
            "org_name": "New Org", "email": "New@Example.com", "phone": "98765 43210",
            "password": PASSWORD, "confirm_password": PASSWORD, "description": "hi",
        })
        self.assertRedirects(response, reverse("events:dashboard"))
        org = Organization.objects.get(name="New Org")
        self.assertEqual(org.user.email, "new@example.com")
        self.assertEqual(org.phone, "9876543210")
        self.assertTrue(org.user.check_password(PASSWORD))  # stored hashed, not plain text
        self.assertNotEqual(org.user.password, PASSWORD)

    def test_duplicate_email_rejected(self):
        make_org("dup@example.com", "Dup")
        response = self.client.post(reverse("accounts:signup"), {
            "org_name": "X", "email": "dup@example.com", "phone": "9876543210",
            "password": PASSWORD, "confirm_password": PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Organization.objects.count(), 1)


class RegistrationTests(TestCase):
    def setUp(self):
        self.org = make_org("o@example.com", "Org")
        self.event = make_event(self.org)
        self.ticket = self.event.tickets.get()
        self.phone_field = self.event.form_fields.get(field_type="phone")
        self.url = reverse("events:public", args=[self.event.slug])

    def payload(self, email="p@example.com", **extra):
        data = {"full_name": "Pat", "email": email, "ticket": self.ticket.pk, f"f_{self.phone_field.pk}": "9876501234"}
        data.update(extra)
        return data

    def test_draft_event_is_hidden(self):
        self.event.status = "draft"
        self.event.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_successful_registration(self):
        response = self.client.post(self.url, self.payload())
        reg = Registration.objects.get()
        self.assertRedirects(response, reverse("events:confirmation", args=[self.event.slug, reg.registration_id]))
        self.assertTrue(reg.registration_id.startswith("EVT-"))
        self.assertEqual(reg.ticket, self.ticket)
        self.assertEqual(reg.phone, "9876501234")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.client.get(response["Location"]).status_code, 200)

    def test_required_dynamic_field_enforced(self):
        data = self.payload()
        data.pop(f"f_{self.phone_field.pk}")
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertEqual(Registration.objects.count(), 0)

    def test_invalid_phone_rejected(self):
        self.client.post(self.url, self.payload(**{f"f_{self.phone_field.pk}": "abc"}))
        self.assertEqual(Registration.objects.count(), 0)

    def test_duplicate_email_blocked(self):
        self.client.post(self.url, self.payload())
        self.client.post(self.url, self.payload())
        self.assertEqual(Registration.objects.count(), 1)

    def test_ticket_sold_out(self):
        self.ticket.quantity = 1
        self.ticket.save()
        self.client.post(self.url, self.payload("one@example.com"))
        self.client.post(self.url, self.payload("two@example.com"))
        self.assertEqual(Registration.objects.count(), 1)
        self.assertFalse(self.event.registration_status()[0])

    def test_event_wide_limit(self):
        self.event.max_registrations = 1
        self.event.save()
        TicketCategory.objects.create(event=self.event, name="VIP", quantity=10)
        self.client.post(self.url, self.payload("one@example.com"))
        self.client.post(self.url, self.payload("two@example.com"))
        self.assertEqual(Registration.objects.count(), 1)

    def test_closed_and_ended_registration(self):
        self.event.status = "closed"
        self.event.save()
        self.client.post(self.url, self.payload())
        self.assertEqual(Registration.objects.count(), 0)
        self.event.status = "published"
        self.event.registration_end = timezone.now() - timedelta(hours=1)
        self.event.save()
        self.client.post(self.url, self.payload())
        self.assertEqual(Registration.objects.count(), 0)

    def test_checkbox_and_dropdown_answers_saved(self):
        interests = FormField.objects.create(event=self.event, label="Interests", field_type="checkbox", options="AI\nWeb", order=5)
        year = FormField.objects.create(event=self.event, label="Year", field_type="dropdown", options="1st\n2nd", order=6)
        data = self.payload(**{f"f_{interests.pk}": ["AI", "Web"], f"f_{year.pk}": "2nd"})
        self.client.post(self.url, data)
        reg = Registration.objects.get()
        self.assertEqual(reg.answers["Interests"], "AI, Web")
        self.assertEqual(reg.answers["Year"], "2nd")

    def test_csv_export_neutralises_formulas(self):
        Registration.objects.create(event=self.event, ticket=self.ticket, full_name="=cmd()", email="x@example.com")
        self.client.login(username="o@example.com", password=PASSWORD)
        body = self.client.get(reverse("events:participants", args=[self.event.pk]) + "?export=csv").content.decode()
        self.assertIn("'=cmd()", body)

    def test_taken_down_event_is_hidden(self):
        self.event.taken_down = True
        self.event.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)


class ClientSideValidationTests(TestCase):
    def test_public_form_uses_browser_validation(self):
        org = make_org("cv@example.com", "CV Org")
        event = make_event(org)
        html = self.client.get(reverse("events:public", args=[event.slug])).content.decode()
        self.assertNotIn("novalidate", html)
        self.assertIn("required", html)
        self.assertIn('type="email"', html)
        self.assertIn("pattern=", html)  # phone field
