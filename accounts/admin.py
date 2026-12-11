from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.db.models import Count

from .models import Organization

User = get_user_model()


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    """Platform-admin view: see every organization and activate/deactivate it."""

    list_display = ("name", "email", "phone", "active", "event_count", "created_at")
    list_select_related = ("user",)
    list_filter = ("user__is_active",)
    search_fields = ("name", "user__email")
    actions = ["activate_organizations", "deactivate_organizations"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_events=Count("events"))

    @admin.display(boolean=True, description="Active", ordering="user__is_active")
    def active(self, obj):
        return obj.user.is_active

    @admin.display(description="Events", ordering="_events")
    def event_count(self, obj):
        return obj._events

    @admin.action(description="Activate selected organizations")
    def activate_organizations(self, request, queryset):
        count = User.objects.filter(organization__in=queryset).update(is_active=True)
        self.message_user(request, f"{count} organization(s) activated.", messages.SUCCESS)

    @admin.action(description="Deactivate selected organizations (blocks login)")
    def deactivate_organizations(self, request, queryset):
        count = User.objects.filter(organization__in=queryset).update(is_active=False)
        self.message_user(request, f"{count} organization(s) deactivated.", messages.WARNING)
