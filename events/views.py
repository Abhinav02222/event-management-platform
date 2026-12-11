"""Organization-side views. Every query is scoped to request.org (server-side access control)."""
import csv
import re
from collections import Counter
from datetime import datetime, time, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q, RestrictedError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from .forms import EventForm, FormFieldForm, SectionForm, TicketForm, ThemeForm
from .models import Event, FormField, PageSection, Registration, TicketCategory
from .public_views import public_context
from .forms import RegistrationForm
from .services import bootstrap_event


# ---------------------------------------------------------------- helpers
def org_required(view):
    """Login required AND the user must own an Organization profile."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            request.org = request.user.organization
        except ObjectDoesNotExist:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def org_event(request, pk):
    """The ONLY way views load an event: it must belong to the logged-in organization."""
    return get_object_or_404(Event, pk=pk, organization=request.org)


def next_order(manager):
    highest = manager.aggregate(m=Max("order"))["m"]
    return 0 if highest is None else highest + 1


def move_item(queryset, obj, direction):
    items = list(queryset)
    index = items.index(obj)
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(items):
        items[index], items[target] = items[target], items[index]
    for position, item in enumerate(items):
        if item.order != position:
            item.order = position
            item.save(update_fields=["order"])


def form_page(request, form, title, submit, cancel_url, multipart=False, hint=""):
    return render(
        request,
        "events/form_page.html",
        {"form": form, "title": title, "submit": submit, "cancel_url": cancel_url, "multipart": multipart, "hint": hint},
    )


# ---------------------------------------------------------------- dashboard
@org_required
def dashboard(request):
    events = Event.objects.filter(organization=request.org)
    today = timezone.localdate()
    context = {
        "total_events": events.count(),
        "active_events": events.filter(status=Event.Status.PUBLISHED, date__gte=today).count(),
        "total_registrations": Registration.objects.filter(event__organization=request.org).count(),
        "upcoming": events.filter(date__gte=today).exclude(status=Event.Status.CANCELLED)
        .annotate(reg_count=Count("registrations")).order_by("date", "start_time")[:5],
        "past": events.filter(date__lt=today).annotate(reg_count=Count("registrations")).order_by("-date")[:5],
        "recent": Registration.objects.filter(event__organization=request.org)
        .select_related("event", "ticket")[:8],
    }
    return render(request, "events/dashboard.html", context)


# ---------------------------------------------------------------- event CRUD
@org_required
def event_create(request):
    form = EventForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            event = form.save(commit=False)
            event.organization = request.org
            event.save()
            bootstrap_event(event)
        messages.success(request, "Event created. Next: set up tickets, the registration form and the landing page.")
        return redirect("events:manage", pk=event.pk)
    return form_page(request, form, "Create a new event", "Create event", reverse("events:dashboard"), True,
                     "Step 1 of 5 - basic details. You can edit everything later.")


@org_required
def event_manage(request, pk):
    event = org_event(request, pk)
    tickets = event.tickets.annotate(taken_count=Count("registrations"))
    created_dates = [timezone.localtime(c).date() for c in event.registrations.values_list("created_at", flat=True)]
    by_day = sorted(Counter(created_dates).items())[-10:]
    peak = max((n for _, n in by_day), default=1)
    context = {
        "event": event,
        "active": "overview",
        "tickets": tickets,
        "total": event.total_taken,
        "seats_remaining": event.seats_remaining,
        "capacity": event.capacity,
        "by_day": [(d, n, round(n * 100 / peak)) for d, n in by_day],
        "public_url": request.build_absolute_uri(event.public_path),
        "has_fields": event.form_fields.exists(),
        "is_open": event.registration_status()[0],
    }
    return render(request, "events/manage.html", context)


@org_required
def event_edit(request, pk):
    event = org_event(request, pk)
    form = EventForm(request.POST or None, request.FILES or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event details updated.")
        return redirect("events:manage", pk=event.pk)
    return form_page(request, form, f"Edit: {event.name}", "Save changes",
                     reverse("events:manage", args=[event.pk]), True)


@org_required
@require_POST
def event_status(request, pk, action):
    event = org_event(request, pk)
    Status = Event.Status
    if action == "publish":
        if event.taken_down:
            messages.error(request, "This event was taken down by the platform admin.")
            return redirect("events:manage", pk=pk)
        if not event.tickets.exists():
            messages.error(request, "Add at least one ticket category before publishing.")
            return redirect("events:tickets", pk=pk)
        event.status = Status.PUBLISHED
        messages.success(request, "Event published. Anyone with the link can now register.")
    elif action == "unpublish":
        event.status = Status.DRAFT
        messages.success(request, "Event unpublished. The public link now shows 'not found'.")
    elif action == "close":
        event.status = Status.CLOSED
        messages.success(request, "Registrations closed.")
    elif action == "reopen":
        event.status = Status.PUBLISHED
        messages.success(request, "Registrations reopened.")
    elif action == "cancel":
        event.status = Status.CANCELLED
        messages.success(request, "Event cancelled.")
    else:
        raise Http404
    event.save(update_fields=["status", "updated_at"])
    return redirect("events:manage", pk=pk)


@org_required
def event_delete(request, pk):
    event = org_event(request, pk)
    if request.method == "POST":
        event.delete()
        messages.success(request, "Event deleted.")
        return redirect("events:dashboard")
    return render(request, "events/confirm_delete.html", {
        "title": "Delete event", "object_name": event.name, "cancel_url": reverse("events:manage", args=[pk]),
        "warning": f"This permanently deletes the event and its {event.total_taken} registration(s).",
    })


# ---------------------------------------------------------------- tickets
@org_required
def tickets(request, pk):
    event = org_event(request, pk)
    form = TicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.event = event
        ticket.save()
        messages.success(request, "Ticket category added.")
        return redirect("events:tickets", pk=pk)
    return render(request, "events/tickets.html", {
        "event": event, "active": "tickets", "form": form,
        "tickets": event.tickets.annotate(taken_count=Count("registrations")),
    })


@org_required
def ticket_edit(request, pk, tid):
    event = org_event(request, pk)
    ticket = get_object_or_404(TicketCategory, pk=tid, event=event)
    form = TicketForm(request.POST or None, instance=ticket)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Ticket category updated.")
        return redirect("events:tickets", pk=pk)
    return form_page(request, form, f"Edit ticket: {ticket.name}", "Save", reverse("events:tickets", args=[pk]))


@org_required
@require_POST
def ticket_delete(request, pk, tid):
    event = org_event(request, pk)
    ticket = get_object_or_404(TicketCategory, pk=tid, event=event)
    try:
        ticket.delete()
        messages.success(request, "Ticket category deleted.")
    except RestrictedError:
        messages.error(request, "This ticket already has registrations, so it cannot be deleted.")
    return redirect("events:tickets", pk=pk)


# ---------------------------------------------------------------- registration form builder
@org_required
def form_builder(request, pk):
    event = org_event(request, pk)
    form = FormFieldForm(request.POST or None, event=event)
    if request.method == "POST" and form.is_valid():
        field = form.save(commit=False)
        field.event = event
        field.order = next_order(event.form_fields)
        field.save()
        messages.success(request, "Field added.")
        return redirect("events:form_builder", pk=pk)
    return render(request, "events/form_builder.html", {
        "event": event, "active": "form", "form": form, "fields": event.form_fields.all(),
        "preview": RegistrationForm(event=event),
    })


@org_required
def form_field_edit(request, pk, fid):
    event = org_event(request, pk)
    field = get_object_or_404(FormField, pk=fid, event=event)
    form = FormFieldForm(request.POST or None, instance=field, event=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Field updated.")
        return redirect("events:form_builder", pk=pk)
    return form_page(request, form, f"Edit field: {field.label}", "Save", reverse("events:form_builder", args=[pk]),
                     hint="Existing registrations keep the answers they already submitted.")


@org_required
@require_POST
def form_field_delete(request, pk, fid):
    event = org_event(request, pk)
    get_object_or_404(FormField, pk=fid, event=event).delete()
    messages.success(request, "Field removed.")
    return redirect("events:form_builder", pk=pk)


@org_required
@require_POST
def form_field_move(request, pk, fid, direction):
    event = org_event(request, pk)
    if direction not in ("up", "down"):
        raise Http404
    move_item(event.form_fields.all(), get_object_or_404(FormField, pk=fid, event=event), direction)
    return redirect("events:form_builder", pk=pk)


# ---------------------------------------------------------------- landing page builder
@org_required
def page_builder(request, pk):
    event = org_event(request, pk)
    form = SectionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        section = form.save(commit=False)
        section.event = event
        section.order = next_order(event.sections)
        section.save()
        messages.success(request, "Section added.")
        return redirect("events:page_builder", pk=pk)
    return render(request, "events/page_builder.html", {
        "event": event, "active": "page", "form": form, "sections": event.sections.all(),
        "help_items": PageSection.HELP.items(),
    })


@org_required
def page_theme(request, pk):
    event = org_event(request, pk)
    form = ThemeForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Page appearance saved.")
        return redirect("events:page_builder", pk=pk)
    return form_page(request, form, "Page appearance & hero", "Save", reverse("events:page_builder", args=[pk]),
                     hint="Pick a layout, colour and font, then use Preview to see the result.")


@org_required
def section_edit(request, pk, sid):
    event = org_event(request, pk)
    section = get_object_or_404(PageSection, pk=sid, event=event)
    form = SectionForm(request.POST or None, instance=section)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Section saved.")
        return redirect("events:page_builder", pk=pk)
    return form_page(request, form, f"Edit section: {section.title}", "Save",
                     reverse("events:page_builder", args=[pk]), hint=section.help_text)


@org_required
@require_POST
def section_delete(request, pk, sid):
    event = org_event(request, pk)
    get_object_or_404(PageSection, pk=sid, event=event).delete()
    messages.success(request, "Section removed.")
    return redirect("events:page_builder", pk=pk)


@org_required
@require_POST
def section_move(request, pk, sid, direction):
    event = org_event(request, pk)
    if direction not in ("up", "down"):
        raise Http404
    move_item(event.sections.all(), get_object_or_404(PageSection, pk=sid, event=event), direction)
    return redirect("events:page_builder", pk=pk)


@org_required
@require_POST
def section_toggle(request, pk, sid):
    event = org_event(request, pk)
    section = get_object_or_404(PageSection, pk=sid, event=event)
    section.visible = not section.visible
    section.save(update_fields=["visible"])
    return redirect("events:page_builder", pk=pk)


@org_required
def event_preview(request, pk):
    event = org_event(request, pk)
    return render(request, "public/event.html", public_context(event, RegistrationForm(event=event), preview=True))


# ---------------------------------------------------------------- participants
def _day_start(value):
    day = parse_date(value or "")
    return timezone.make_aware(datetime.combine(day, time.min)) if day else None


def filtered_registrations(request, event):
    registrations = event.registrations.select_related("ticket")
    q = request.GET.get("q", "").strip()
    if q:
        registrations = registrations.filter(
            Q(full_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(registration_id__icontains=q)
        )
    ticket = request.GET.get("ticket", "")
    if ticket.isdigit():
        registrations = registrations.filter(ticket_id=int(ticket))
    start = _day_start(request.GET.get("date_from"))
    if start:
        registrations = registrations.filter(created_at__gte=start)
    end = _day_start(request.GET.get("date_to"))
    if end:
        registrations = registrations.filter(created_at__lt=end + timedelta(days=1))
    return registrations


def csv_safe(value):
    """Stop spreadsheet formula injection (=, +, -, @) when organizers open the CSV in Excel."""
    text = str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"\+?[0-9]+", text):
        return "'" + text
    return text


def export_csv(event, registrations):
    labels = [f.label for f in event.form_fields.all()]
    extra = []
    for reg in registrations:
        extra += [k for k in reg.answers if k not in labels and k not in extra]
    labels += extra
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{event.slug}-participants.csv"'
    writer = csv.writer(response)
    writer.writerow(["Registration ID", "Name", "Email", "Phone", "Ticket", "Registered at"] + labels)
    for reg in registrations:
        row = [reg.registration_id, reg.full_name, reg.email, reg.phone, reg.ticket.name,
               timezone.localtime(reg.created_at).strftime("%Y-%m-%d %H:%M")]
        row += [reg.answers.get(label, "") for label in labels]
        writer.writerow([csv_safe(v) for v in row])
    return response


@org_required
def participants(request, pk):
    event = org_event(request, pk)
    registrations = filtered_registrations(request, event)
    if request.GET.get("export") == "csv":
        return export_csv(event, registrations)
    page = Paginator(registrations, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("export", None)
    return render(request, "events/participants.html", {
        "event": event, "active": "participants", "page": page, "count": registrations.count(),
        "tickets": event.tickets.all(), "querystring": params.urlencode(), "filters": request.GET,
    })


@org_required
def participant_detail(request, pk, rid):
    event = org_event(request, pk)
    registration = get_object_or_404(Registration.objects.select_related("ticket"), pk=rid, event=event)
    return render(request, "events/participant_detail.html",
                  {"event": event, "active": "participants", "reg": registration})
