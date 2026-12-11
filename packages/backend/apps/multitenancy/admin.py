from django.contrib import admin
from django.utils.html import format_html

from . import models


@admin.register(models.Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "type")


@admin.register(models.TenantMembership)
class TenantMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "role", "user_display", "invitee_email_display", "tenant", "status_display", "created_at")
    list_filter = ("is_accepted", "role", "tenant__name", "created_at")
    search_fields = ("user__email", "invitee_email_address", "tenant__name")
    readonly_fields = ("created_at", "updated_at", "invitation_accepted_at")
    list_select_related = ("user", "tenant")

    def get_queryset(self, request):
        """
        Override the manager's get_queryset to show all memberships including pending invitations.
        This bypasses the TenantMembershipManager's filtering that only shows accepted memberships.
        """
        return models.TenantMembership.objects.get_all()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # An invitation has no user until the invitee registers
        if db_field.name == "user":
            kwargs["required"] = False
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def user_display(self, obj):
        """Display user information or indicate pending invitation"""
        if obj.user:
            return obj.user.email
        return "—"

    user_display.short_description = "User"

    def invitee_email_display(self, obj):
        """Display invitee email for invitations (pending or accepted)"""
        if obj.invitee_email_address:
            if not obj.is_accepted:
                return obj.invitee_email_address
            else:
                # Show historical data for accepted invitations
                return format_html('<span style="color: gray;">{} (accepted)</span>', obj.invitee_email_address)
        return "—"

    invitee_email_display.short_description = "Invitee Email"

    def status_display(self, obj):
        """Display invitation status with color coding"""
        if obj.is_accepted:
            return format_html('<span style="color: {};">{}</span>', "green", "✓ Accepted")
        else:
            return format_html('<span style="color: {};">{}</span>', "orange", "⏳ Pending")

    status_display.short_description = "Status"
